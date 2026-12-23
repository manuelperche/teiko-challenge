.PHONY: setup pipeline outputs clean test

setup:
	python3 -m pip install -r requirements.txt

pipeline:
	python3 load_data.py

outputs:
	python3 generate_outputs.py

test:
	python3 -m pytest -q

clean:
	rm -f samples.db
	rm -f output/*.csv
