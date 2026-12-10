# Thin aliases over the scripts. Without make (Windows): run the command after the colon by hand.
RUN = docker compose run --rm api python -m

run-strong:
	$(RUN) scripts.run_agent strong

run-weak:
	$(RUN) scripts.run_agent weak

eval:            # Task 4: full suite on dev for both versions, then the regression gate
	$(RUN) scripts.task4 suite --version strong --split dev
	$(RUN) scripts.task4 suite --version weak --split dev
	$(RUN) scripts.task4 regress

.PHONY: run-strong run-weak eval
