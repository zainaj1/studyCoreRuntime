# Runtime application

`main.py` exports the AgentCore app from `studycore_runtime.runtime`.
The public payload is exactly `{userId,jobId}`; prompt/files are not public inputs.

See the [runtime overview](../../README.md) and
[current deployment guide](../../../studyCoreBackend/docs/agentcore-lambda-setup.md).

Run `uv sync --frozen`, then `.venv/bin/python -m unittest discover -s tests`.
The visual loader supports additional formats for local helper use, but job upload
and discovery support only TXT, PNG, JPEG and PDF. PDFs are limited to 50 pages.
