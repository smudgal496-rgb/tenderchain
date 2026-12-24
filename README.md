# TenderChain

A tender and contract management system that uses a blockchain to prevent tampering and machine learning to spot suspicious bids. Final year project by a team of three.

## Run it

You need Python 3.11 or newer. Open a terminal in this folder:

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m pytest
python run.py
```

Then open http://127.0.0.1:5000. The first start creates demo data, so wait until the address appears in the terminal.

To open the site from other devices on the same Wi-Fi, run `python run.py --lan` and use the address it prints. Only do this on a network you trust, because the demo passwords are public.

On Mac or Linux, activate with `source .venv/bin/activate`.

| Demo login | Role |
| --- | --- |
| `officer` | Creates tenders, awards contracts, approves milestones |
| `auditor` | Verifies bidders, investigates collusion, runs the attack simulator |
| `deccan`, `greenline`, `shakti` and others | Bidders |

Every demo password is `demo123`. To start again with fresh data, stop the program and delete the `data` folder.

## Put it online

GitHub stores the code, but GitHub Pages cannot run Python. Use a Python hosting service that reads from GitHub. This project includes settings for Render:

1. Upload this folder to a GitHub repository. Keep the folder structure as it is.
2. On Render, choose New, then Blueprint, and select the repository. It reads `render.yaml`.
3. Wait for the first start, which creates the demo data.

Services that use a `Procfile` can run it too. Keep the setting of one worker (see `wsgi.py`).

The demo passwords are public, so never enter real information. If the hosting service does not keep files, the site returns to fresh demo data after a restart.

## Folders

| Folder | What it contains |
| --- | --- |
| `blockchain` | The blockchain, written from scratch: hashing, signatures, blocks, smart contract, three nodes |
| `ml` | The AI: features, models written from scratch, training, text matching |
| `web` | The Flask website and the demo data |
| `archive` | The real dataset: City of Asheville contracts |
| `docs` | Explanation guide, report and slides |
| `tests` | Automatic tests |

`python -m ml.train` trains the models again and prints all the scores.

## Limits

- The three nodes run on one computer. A real system would put them in different organisations.
- The fraud and collusion models are trained on simulated bids, because public data has no fraud labels.
- This is a learning project. It has not been security tested for real tenders.
