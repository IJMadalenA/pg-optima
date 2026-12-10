"""Gate 1 RED scaffolding: non-functional eval runner surface."""


class DatasetError(ValueError): ...


def load_cases(path, *, strict=False):
    return []


def build_fake_provider(case):
    raise NotImplementedError


def evaluate_cases(cases, run_case):
    raise NotImplementedError


def report_to_dict(report):
    return {}
