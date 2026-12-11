import argparse
from pathlib import Path
import numpy as np
from raw_lca import Config, process, export_report
from raw_lca.synthetic import edge_scene

parser=argparse.ArgumentParser(description='Synthetic Bayer LCA regression demonstration')
parser.add_argument('--output',default='demo_output'); parser.add_argument('--backend',default='cpu',choices=['cpu','numba','cuda'])
args=parser.parse_args(); dest=Path(args.output); dest.mkdir(parents=True,exist_ok=True)
frame,truth=edge_scene(); result=process(frame,config=Config(max_rois=70),backend=args.backend)
truth.save(dest/'ground_truth.json'); export_report(result,dest)
np.savez_compressed(dest/'cfa.npz',original=frame.mosaic,corrected=result.correction.mosaic,valid=result.correction.valid,cfa=frame.cfa)
if result.applied: result.profile.save(dest/'accepted_profile.json')
print(result.status,result.statistics.get('verification'))
