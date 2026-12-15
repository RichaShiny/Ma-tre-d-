# Failure discovery and review sampling

Run the independent intent benchmark, then compare a new report against an earlier report:

```bash
python -m app.benchmark --output data/baseline.json
python -m app.benchmark --configured-model --repeats 3 --output data/candidate.json
python -m app.discovery data/candidate.json --known data/baseline.json --output data/review-queue.json
```

The second command requires a configured, running Ollama model. For a no-provider demo, the discovery tests construct known and novel failure signatures.

The pipeline turns categorical diagnostic findings into signed feature-hashed vectors, uses cosine similarity and deterministic complete-link greedy grouping, compares each failure to a historical reference, and prioritizes novel candidates and cluster representatives. Random sampling of apparent successes complements targeted failure review. It retains scenario metadata but no raw conversation messages. Novelty is unknown when no historical reference is supplied.

This is feature embedding over existing diagnostic labels, **not** Sentence-BERT or semantic clustering of conversations. It can discover unfamiliar combinations of known diagnostic labels, but it cannot identify an entirely unobserved failure without an independent detector or human review. Similarity thresholds are uncalibrated; hash collisions and sparse labels can affect results. A cluster is a review hypothesis, not a root-cause diagnosis. The current benchmark is synthetic text only. No production traffic, human review outcomes, or live audio quality are claimed.

The next stage is consented, de-identified audio/transcript ingestion with a separate semantic embedding adapter and reviewed scenario promotion. Do not send guest recordings to external services without appropriate consent and controls.
