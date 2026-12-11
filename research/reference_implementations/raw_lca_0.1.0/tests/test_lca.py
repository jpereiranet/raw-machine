import json
import numpy as np
import pytest
from raw_lca import *
from raw_lca.synthetic import edge_scene

@pytest.mark.parametrize('cfa',['RGGB','BGGR','GBRG','GRBG'])
@pytest.mark.parametrize('method',['bilinear','catmull_rom','lanczos3'])
def test_constant_and_identity(cfa,method):
    p=np.array(list(cfa)).reshape(2,2); y,x=np.mgrid[:65,:81]; a=np.select([p[y%2,x%2]=='R',p[y%2,x%2]=='G'],[.7,.4],default=.2).astype('float32'); f=Frame(a,cfa)
    ident=apply_lca(f,Profile(f.geometry),interpolation=method); assert np.array_equal(a,ident.mosaic)
    shifted=apply_lca(f,manual_profile(f.geometry,1.3,-1.7),interpolation=method); assert np.allclose(a,shifted.mosaic,atol=1e-6); assert shifted.invalid_fraction>0
    assert np.array_equal(a[p[y%2,x%2]=='G'],shifted.mosaic[p[y%2,x%2]=='G'])

def test_exact_phase_and_sign():
    a=np.arange(65*81,dtype='float32').reshape(65,81); f=Frame(a,'RGGB'); p=manual_profile(f.geometry,red_xy=(2,0),blue_xy=(0,-2)); c=apply_lca(f,p)
    assert np.array_equal(c.mosaic[0::2,0:-2:2],a[0::2,2::2]); assert np.array_equal(c.mosaic[3::2,1::2],a[1:-2:2,1::2]); assert not c.valid[0,-1]

def test_profile_contract(tmp_path):
    f,p=edge_scene(shape=(128,192)); path=tmp_path/'p.json'; p.save(path); q=Profile.load(path); assert q==p
    imported=profile_from_external_mapper(f.geometry,p.map); assert max(imported.metadata['external_grid_max_error_px'].values())<1e-8
    with pytest.raises(ValueError): apply_lca(Frame(np.zeros((32,32),np.float32),'RGGB'),p)
    with pytest.raises(ValueError): Profile(f.geometry,(-2,))

def test_auto():
    f,p=edge_scene(); r=process(f,config=Config(max_rois=70)); print(r.status,r.statistics)
    assert r.applied, r.statistics
    assert abs(sum(r.profile.red)*p.radius-2.)<.30
    assert abs(sum(r.profile.blue)*p.radius+1.5)<.30
    for c in 'RB': assert r.statistics['verification'][c]['after_projected_rms_px']<.35
    json.dumps(r.to_dict(),allow_nan=False)

def test_zero_and_flat():
    f,_=edge_scene(red_px=0,blue_px=0); r=process(f,config=Config(max_rois=40)); assert not r.applied and np.array_equal(f.mosaic,r.correction.mosaic)
    f=Frame(np.ones((128,128),np.float32),'RGGB'); r=process(f); assert not r.applied and r.status=='INSUFFICIENT_FEATURES'

def test_mask():
    a=np.ones((64,64),np.float32); m=np.ones_like(a,dtype=bool); m[20,20]=False; f=Frame(a,'RGGB',m); p=manual_profile(f.geometry,red_xy=(2,0)); c=apply_lca(f,p); assert not c.valid[20,18]; assert c.valid[20,20]

def test_roi():
    f,p=edge_scene(); roi=(32,32,80,80); r=process(f,mode='auto_roi',roi=roi); assert not r.applied; print('roi',r.status,r.statistics)
    assert r.status=='ROI_EXTRAPOLATION_REQUIRED',r.statistics

@pytest.mark.parametrize('method',['bilinear','catmull_rom','lanczos3'])
def test_numba_parity(method):
    pytest.importorskip('numba'); f,p=edge_scene(shape=(101,133),cfa='GBRG'); a=apply_lca(f,p,interpolation=method); b=apply_lca(f,p,interpolation=method,backend='numba'); assert np.array_equal(a.valid,b.valid); assert np.allclose(a.mosaic,b.mosaic,atol=2e-6)

def test_roi_explicit_and_profile(tmp_path):
    f,p=edge_scene(); roi=(32,32,80,80); r=process(f,mode='auto_roi',roi=roi,config=Config(allow_roi_extrapolation=True)); assert r.applied and r.status=='CORRECTION_APPLIED_LOCAL_EVIDENCE'; assert not r.statistics['verification']['independent_of_fit']
    a=process(f,mode='profile',profile=p,diagnose=False); assert a.applied and a.status=='CORRECTION_APPLIED_UNVERIFIED'
    pytest.importorskip('matplotlib'); export_report(r,tmp_path); assert (tmp_path/'diagnostic.json').exists(); assert (tmp_path/'esf_00.png').exists()

def test_nonlinear_fit():
    g=Geometry(1800,2400,'RGGB'); R=Profile(g).radius; p=Profile(g,red=(.4/R,2.1/R),blue=(-.7/R,-1.3/R)); rng=np.random.default_rng(42); obs=[]
    for _ in range(250):
        x,y=rng.uniform([0,0],[g.width-1,g.height-1]); q=np.array([x,y])-g.center; n=q/max(np.linalg.norm(q),1e-12); o={'x':x,'y':y,'normal':n.tolist(),'accepted':True,'profiles':{'G':{'mu':0}},'shift':{},'se':{'R':.02,'B':.02}}
        for c in 'RB':
            u,v=p.map(c,x,y); o['shift'][c]=float(np.dot(n,[u-x,v-y])+rng.normal(0,.01))
        obs.append(o)
    est=fit_lca(obs,g); assert est.status=='ESTIMATED'; assert len(est.profile.red)==2; assert abs(sum(est.profile.red)*R-2.5)<.05; assert len(est.holdout)>0

def test_external_rejects_non_tca():
    g=Geometry(100,120,'RGGB')
    with pytest.raises(ValueError): profile_from_external_mapper(g,lambda c,x,y:(x+1,y))

def test_saturated_edge():
    f,p=edge_scene(); f.white_level=.35; r=process(f,mode='auto_roi',roi=(32,32,80,80)); assert not r.applied
