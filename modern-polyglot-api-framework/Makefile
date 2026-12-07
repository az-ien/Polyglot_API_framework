.PHONY: install generate-fuzz test-ts test-java test-python test-all report

install:
	npm --prefix suites/playwright-ts install
	python -m pip install -r ai-generator/requirements.txt
	python -m pip install -r suites/python-pytest/requirements.txt
	mvn -B -f suites/java-restassured/pom.xml dependency:resolve

generate-fuzz:
	python ai-generator/generate_payloads.py

test-ts:
	npm --prefix suites/playwright-ts test

test-java:
	mvn -B -f suites/java-restassured/pom.xml test
	npx --yes junit-to-ctrf "suites/java-restassured/target/surefire-reports/TEST-*.xml" -o reports/ctrf-java.json -t rest-assured

test-python:
	python -m pytest --ctrf reports/ctrf-pytest.json --rootdir suites/python-pytest suites/python-pytest

test-all: test-ts test-java test-python report

report:
	python scripts/merge_ctrf.py
