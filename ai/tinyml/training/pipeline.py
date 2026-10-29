import argparse
from ai.tinyml.training.train import run
from ai.tinyml.training.export_header import export

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--dataset', choices=['synthetic', 'raw'], required=True)
    run(parser.parse_args().dataset)
    export()
