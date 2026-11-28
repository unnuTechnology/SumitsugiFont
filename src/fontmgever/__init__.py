"""fontmgever - config-driven font fusion.

The package is organised as a small pipeline:

    config  ->  upstream  ->  fetch  ->  normalize  ->  freeze  ->  merge  ->  post  ->  hint  ->  verify  ->  package

Each stage is a plain function that takes explicit inputs and returns explicit
outputs, so the whole build can be exercised offline with local font files.
"""

__version__ = "0.1.0"
