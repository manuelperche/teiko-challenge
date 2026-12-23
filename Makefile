.PHONY: setup pipeline outputs clean test frontend-setup frontend

setup:
	python3 -m pip install -r requirements.txt

pipeline:
	python3 load_data.py

outputs:
	python3 generate_outputs.py

test:
	python3 -m pytest -q

frontend-setup:
	python3 -m venv api/.venv
	api/.venv/bin/python -m pip install -r api/requirements.txt
	npm ci --prefix frontend

frontend:
	npm run build --prefix frontend
	api/.venv/bin/python -c "import uvicorn; from api.app import create_app; uvicorn.run(create_app('samples.db', static_dir='frontend/dist'), host='127.0.0.1', port=8000)"

clean:
	rm -f samples.db
	rm -f output/*.csv
