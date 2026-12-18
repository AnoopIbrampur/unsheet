PYTHON ?= python3

.PHONY: setup dev test lint demo

setup:
	$(PYTHON) -c 'import sqlite3, sys; assert sys.version_info >= (3, 11), "Python 3.11+ required"; print("Unsheet local setup ready")'

dev:
	$(PYTHON) -m unsheet.server

test:
	$(PYTHON) -m unittest discover -s tests -v

lint:
	$(PYTHON) -m compileall -q unsheet tests
	@for module in web/*.js; do node --input-type=module --check < "$$module" || exit; done

demo:
	$(PYTHON) -m unsheet.demos
