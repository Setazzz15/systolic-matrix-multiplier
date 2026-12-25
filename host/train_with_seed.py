"""Runs cifar10_training.py as it is, but with a fixed random seed, so that the training can be repeated.

    python train_with_seed.py 1        this is how docs/training_log.txt was made
"""
import runpy
import sys

import numpy as np
import torch

seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
np.random.seed(seed)
torch.manual_seed(seed)
runpy.run_path("cifar10_training.py", run_name="__main__")
