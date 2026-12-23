.PHONY: setup pipeline outputs clean

setup:
	python3 -m pip install -r requirements.txt

pipeline:
	python3 load_data.py

outputs:
	python3 generate_outputs.py

clean:
	rm -f samples.db
	rm -f output/*.csv
