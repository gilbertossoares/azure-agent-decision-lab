"""Small, synthetic inputs for the CLI and the live smoke tests."""

from pathlib import Path

from .models import (
    ChoiceQuestion,
    DecisionRequest,
    ImageAsset,
    NoulCriteria,
    NoulQuestion,
    Question,
    ScoreQuestion,
)

EXAMPLES = ("noul", "choice", "score", "batch", "image")


def example_request(name: str, image_path: Path | None = None) -> DecisionRequest:
    if name == "image":
        if image_path is None:
            raise ValueError("The image example requires a PNG or JPEG file.")
        match image_path.suffix.lower():
            case ".png":
                image_format = "png"
            case ".jpg" | ".jpeg":
                image_format = "jpeg"
            case _:
                raise ValueError("Use a file with a .png, .jpg, or .jpeg extension.")

        name = f"sample.{image_format}"
        return DecisionRequest(
            state=f"Inspect the supplied image: image:{name}",
            questions={"red_shape": NoulQuestion(instructions="Is the main shape red?")},
            assets={name: ImageAsset.from_bytes(image_path.read_bytes(), format=image_format)},
        )

    questions: dict[str, Question] = {
        "noul": NoulQuestion(
            instructions="Has the customer reported this issue before?",
            criteria=NoulCriteria(
                true="The customer refers to an earlier report or support contact.",
                false="There is no mention of an earlier report or support contact.",
            ),
        ),
        "choice": ChoiceQuestion(
            instructions="Which team should review the primary issue in this ticket?",
            criteria={
                "billing": "Payments, charges, and invoices",
                "engineering": "Software defects and service outages",
                "support": "Account and how-to questions",
            },
        ),
        "score": ScoreQuestion(
            instructions="How severe is the service disruption described in the ticket?",
            criteria=[
                "Visual issue with no impact on functionality",
                "Feature impaired with a viable workaround",
                "Key feature unavailable with no workaround",
                "Core service unavailable for many customers",
            ],
        ),
    }
    return DecisionRequest(
        state={"message": "Checkout is down across our stores. I reported this yesterday."},
        questions=questions if name == "batch" else {name: questions[name]},
    )
