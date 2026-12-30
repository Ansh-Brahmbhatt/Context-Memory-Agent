.PHONY: install run test docker-up docker-down mcp

install:
	python -m pip install -r requirements.txt

run:
	uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

test:
	pytest -q

docker-up:
	docker compose up --build -d

docker-down:
	docker compose down

mcp:
	python -m app.mcp_server
