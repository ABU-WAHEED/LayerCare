
"""
LayerCare – Image Model Service
Loads the trained Keras droppings model and returns predictions.

Supported classes:
1. Coccidiosis
2. Healthy
3. NewCastle
4. Salmonella

The feathers model is no longer used in the assessment workflow.
"""

from pathlib import Path

import numpy as np
from tensorflow.keras.models import load_model
from tensorflow.keras.preprocessing.image import load_img, img_to_array


# ----------------------------------------------------------
# Paths
# ----------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BASE_DIR / "models"

DROPPINGS_MODEL_PATH = MODELS_DIR / "best_finetuned_model.keras"

IMG_SIZE = (224, 224)


# ----------------------------------------------------------
# Model classes
# ----------------------------------------------------------

# This order MUST match the class order used during model training.
DROPPINGS_CLASSES = [
    "Coccidiosis",  # 0
    "Healthy",      # 1
    "NewCastle",    # 2
    "Salmonella"    # 3
]


# ----------------------------------------------------------
# Lazy model loading
# ----------------------------------------------------------

_droppings_model = None


def get_droppings_model():
    """
    Load the droppings model only when it is first required.
    Subsequent calls reuse the already-loaded model.
    """
    global _droppings_model

    if _droppings_model is None:

        if not DROPPINGS_MODEL_PATH.exists():
            raise FileNotFoundError(
                f"Droppings model not found: {DROPPINGS_MODEL_PATH}"
            )

        _droppings_model = load_model(DROPPINGS_MODEL_PATH)

        print("LayerCare droppings model loaded successfully.")

    return _droppings_model


# ----------------------------------------------------------
# Image preprocessing
# ----------------------------------------------------------

def preprocess_image(image_path: str) -> np.ndarray:
    """
    Load and preprocess an image for the droppings model.

    The image is:
    - Converted to RGB.
    - Resized to 224 × 224.
    - Converted to a NumPy array.
    - Expanded to include the batch dimension.

    No additional normalization is applied because the trained
    model may already contain its own rescaling layer.
    """

    img = load_img(
        image_path,
        target_size=IMG_SIZE,
        color_mode="rgb"
    )

    arr = img_to_array(img)

    # Shape: (1, 224, 224, 3)
    arr = np.expand_dims(arr, axis=0)

    return arr


# ----------------------------------------------------------
# Droppings Prediction
# ----------------------------------------------------------

def predict_droppings(image_path: str) -> dict:
    """
    Predict the disease class from a droppings image.

    Returns:
        predicted_class
        confidence
        all_probabilities
        coccidiosis_confidence
        healthy_confidence
        newcastle_confidence
        salmonella_confidence

    All confidence values are percentages.
    """

    model = get_droppings_model()

    img = preprocess_image(image_path)

    predictions = model.predict(img, verbose=0)[0]

    if len(predictions) != len(DROPPINGS_CLASSES):
        raise ValueError(
            "Droppings model output does not match the expected "
            f"{len(DROPPINGS_CLASSES)} classes. "
            f"Received {len(predictions)} outputs."
        )

    predicted_idx = int(np.argmax(predictions))

    predicted_class = DROPPINGS_CLASSES[predicted_idx]

    confidence = float(predictions[predicted_idx] * 100)

    all_probs = {
        class_name: round(float(predictions[i] * 100), 1)
        for i, class_name in enumerate(DROPPINGS_CLASSES)
    }

    return {
        "predicted_class": predicted_class,
        "confidence": round(confidence, 1),

        "all_probabilities": all_probs,

        # Convenience fields used by the assessment service.
        "coccidiosis_confidence": all_probs["Coccidiosis"],
        "healthy_confidence": all_probs["Healthy"],
        "newcastle_confidence": all_probs["NewCastle"],
        "salmonella_confidence": all_probs["Salmonella"],
    }


# ----------------------------------------------------------
# Quick self-test
# ----------------------------------------------------------

if __name__ == "__main__":

    print("LayerCare Model Service")
    print("-----------------------")

    print("Models directory:", MODELS_DIR)
    print(
        "Droppings model exists:",
        DROPPINGS_MODEL_PATH.exists()
    )

    if DROPPINGS_MODEL_PATH.exists():

        model = get_droppings_model()

        print("Model loaded successfully.")
        print("Expected classes:", DROPPINGS_CLASSES)
        print("Model output shape:", model.output_shape)

    else:
        print("Droppings model file was not found.")
