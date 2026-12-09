-- Runs once, on the first start of an empty postgres volume.
CREATE EXTENSION IF NOT EXISTS vector;   -- in the tickets DB: FAQ embeddings
CREATE DATABASE mlflow;                  -- MLflow backend store
