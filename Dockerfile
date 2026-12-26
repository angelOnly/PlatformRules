FROM python:3.12-slim AS runtime
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1 PYTHONPATH=/app/src
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir --disable-pip-version-check -r requirements.txt
COPY src/ src/
COPY server.py ./

# 编目、校验在镜像构建期间完成。任何坏稿都应阻止发布。
FROM runtime AS compiler
COPY rules/ rules/
COPY plugins/creatorbrain/skills/curate-creator-handbook/scripts/ plugins/creatorbrain/skills/curate-creator-handbook/scripts/
COPY plugins/creatorbrain/skills/curate-creator-handbook/assets/ plugins/creatorbrain/skills/curate-creator-handbook/assets/
COPY 运营手册/ 运营手册/
RUN python plugins/creatorbrain/skills/curate-creator-handbook/scripts/handbook.py 运营手册 --snapshot /app/knowledge.sqlite3 && \
    python -c "from pathlib import Path; from creatorbrain.db.index import check_index; print(check_index(Path('/app/knowledge.sqlite3')))"

FROM runtime
COPY --from=compiler /app/knowledge.sqlite3 ./
COPY docs/architecture.md docs/architecture.md
EXPOSE 8000
HEALTHCHECK --start-period=10s --interval=15s --timeout=5s --retries=3 \
  CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/health', timeout=3).close()"]
CMD ["python", "server.py", "--http", "--host", "0.0.0.0"]
