"""Exercise the command registration without loading audio or engine modules."""

import argparse

from parley import agent

parser = argparse.ArgumentParser(prog="parley")
agent.add_commands(parser.add_subparsers(required=True))
args = parser.parse_args()
raise SystemExit(args.func(args))
