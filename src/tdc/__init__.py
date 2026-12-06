"""trial-data-contracts: governed clinical-trial data for an enrolment early-warning agent."""

import pandas as _pd

try:  # plain object strings: the lab builds many small frames, where Arrow-backed strings are slower
    _pd.set_option("future.infer_string", False)
except (KeyError, ValueError, _pd.errors.OptionError):  # pragma: no cover - older or newer pandas
    pass
