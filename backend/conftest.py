def pytest_addoption(parser):
    parser.addoption("--llm", action="store_true", default=False, help="run live LLM tests")
