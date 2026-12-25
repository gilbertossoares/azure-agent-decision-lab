"""TF-IDF and logistic regression with explicit local artifact persistence."""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from ..errors import UnsupportedDecisionError
from ..evidence import DecisionEvidence, ProviderResult, ProviderTiming
from ..models import ChoiceQuestion, DecisionRequest, NonEmptyText


class TrainingExample(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    state: NonEmptyText | dict[str, JsonValue] | list[JsonValue] = Field(repr=False)
    label: NonEmptyText | bool


class TrainingTask(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    question_type: Literal["noul", "choice"]
    examples: list[TrainingExample] = Field(min_length=2, repr=False)


class TrainingSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    version: NonEmptyText
    tasks: dict[NonEmptyText, TrainingTask] = Field(min_length=1, repr=False)


def _text(state: JsonValue) -> str:
    return (
        state if isinstance(state, str) else json.dumps(state, sort_keys=True, ensure_ascii=False)
    )


class ClassicalMLProvider:
    provider_id = "classical_ml"

    def __init__(self, *, version: str, classifiers: dict) -> None:
        self._version = version
        self._classifiers = dict(classifiers)

    @classmethod
    def train(cls, spec: TrainingSpec) -> "ClassicalMLProvider":
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.linear_model import LogisticRegression
        from sklearn.pipeline import make_pipeline

        classifiers = {}
        for name, task in spec.tasks.items():
            labels = [example.label for example in task.examples]
            expected_type = bool if task.question_type == "noul" else str
            if (
                not all(isinstance(label, expected_type) for label in labels)
                or len(set(labels)) < 2
            ):
                raise ValueError("Training requires at least two distinct labels of the task type.")
            model = make_pipeline(
                TfidfVectorizer(), LogisticRegression(random_state=0, max_iter=1000)
            )
            model.fit([_text(example.state) for example in task.examples], labels)
            classifiers[name] = (task.question_type, model)
        return cls(version=spec.version, classifiers=classifiers)

    def save(self, path: Path) -> None:
        import joblib
        import sklearn

        with NamedTemporaryFile(dir=path.parent, prefix=".model-", delete=False) as handle:
            temporary = Path(handle.name)
        try:
            joblib.dump(
                {
                    "format": 1,
                    "sklearn_version": sklearn.__version__,
                    "version": self._version,
                    "classifiers": self._classifiers,
                },
                temporary,
            )
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)

    @classmethod
    def load(cls, path: Path, *, trusted: bool = False) -> "ClassicalMLProvider":
        if trusted is not True:
            raise ValueError("Load only a trusted local model artifact.")
        import joblib
        import sklearn

        artifact = joblib.load(path)
        if (
            not isinstance(artifact, dict)
            or artifact.get("format") != 1
            or artifact.get("sklearn_version") != sklearn.__version__
            or not isinstance(artifact.get("version"), str)
            or not isinstance(artifact.get("classifiers"), dict)
        ):
            raise ValueError("The artifact requires the same supported scikit-learn version.")
        return cls(version=artifact["version"], classifiers=artifact["classifiers"])

    def evaluate(self, request: DecisionRequest) -> ProviderResult:
        started = perf_counter()
        if request.assets:
            raise UnsupportedDecisionError("The classical provider supports text and JSON only.")
        answers = {}
        text = _text(request.state)
        for name, question in request.questions.items():
            classifier = self._classifiers.get(name)
            if question.type == "score" or classifier is None or classifier[0] != question.type:
                raise UnsupportedDecisionError("Register a matching Noul or Choice classifier.")
            model = classifier[1]
            binary = question.type == "noul"
            labels = (
                ["true" if label else "false" for label in model.classes_]
                if binary
                else (model.classes_.tolist())
            )
            if isinstance(question, ChoiceQuestion) and set(labels) != question.criteria.keys():
                raise UnsupportedDecisionError("Trained classes must match the request options.")
            distribution = dict(
                zip(labels, map(float, model.predict_proba([text])[0]), strict=True)
            )
            selected = max(distribution, key=distribution.__getitem__)
            answers[name] = DecisionEvidence(
                question_type=question.type,
                selected_class=(selected == "true") if binary else selected,
                selected_probability=distribution[selected],
                proposition_probability=distribution["true"] if binary else None,
                probability_distribution=distribution,
            )
        return ProviderResult(
            provider_id=self.provider_id,
            model_id=self._version,
            answers=answers,
            timing=ProviderTiming(provider_ms=(perf_counter() - started) * 1000),
        )
