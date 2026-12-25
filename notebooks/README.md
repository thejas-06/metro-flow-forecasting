# Research walkthrough

Open the numbered notebooks from either the repository root or this directory using a Python kernel with the project requirements installed. Each active notebook contains saved results and can run independently. Notebook 06 rebuilds into a temporary directory and checks the packaged artifact.

| Notebook | Question |
|---|---|
| 01 Data loading | Which station-hour keys have observations in both feeds? |
| 02 Exploration | How do hourly demand and recording coverage vary within the fitting period? |
| 03 Features | Which inputs are available before a passenger travels? |
| 04 Model selection | Which weekly profile or matrix factorization model performs best on future date blocks? |
| 05 Forecast error and community use | Which stations have large errors, and how can riders compare a travel window? |
| 06 Production pipeline | Does rebuilding reproduce the packaged forecast and evaluation? |

The original LSTM notebook is preserved in `archive/` as a historical experiment. Its scaled-label export and row-based sequence assumptions are documented in the earlier project audit. The deployed model uses the active workflow above.
