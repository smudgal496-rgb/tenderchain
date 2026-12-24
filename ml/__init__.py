"""Part 2 of the project: the AI/ML features.

contracts.py  loads the real Asheville contracts and labels cost overruns
simulate.py   creates simulated bids, because the real data has no losing bids or fraud labels
features.py   turns raw bids into numbers a model can learn from
nlp.py        TF-IDF text matching, written from scratch
nlp_pairs.py  labelled sentence pairs used to tune and test nlp.py
models.py     logistic regression and random forest, written from scratch
train.py      trains, compares and tests the models
engine.py     uses the trained models inside the website
"""
