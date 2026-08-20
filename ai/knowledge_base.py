"""A small, curated knowledge base — NOT live patient data. This is the
"semantic" path described in CHATBOT_DATABASE_MECHANISM.md §11: general
reference notes (e.g. "what is a normal ejection fraction?") that don't map
to a SQL query the way a patient's own records do. Keep this list short and
carefully reviewed — everything in it is effectively something SmartCare AI
might present as fact, so nothing here should be controversial or medically
risky advice; it's context, not a diagnosis engine.
"""

DOCUMENTS = [
    {
        "id": "ef-normal-range",
        "title": "Normal ejection fraction range",
        "text": (
            "Ejection fraction (EF) measures the percentage of blood the left "
            "ventricle pumps out with each heartbeat. A normal EF is generally "
            "50-70%. 41-49% is considered borderline/mildly reduced, and 40% or "
            "below is generally classified as reduced (heart failure with reduced "
            "ejection fraction, HFrEF). EF alone doesn't diagnose a condition — "
            "it's one input among several a clinician reviews."
        ),
    },
    {
        "id": "bp-categories",
        "title": "Blood pressure categories",
        "text": (
            "Normal blood pressure is roughly below 120/80 mmHg. Elevated is "
            "120-129 systolic with diastolic below 80. Stage 1 hypertension is "
            "130-139/80-89. Stage 2 hypertension is 140/90 or higher. A "
            "hypertensive crisis (180/120 or higher) needs urgent medical "
            "attention. A single high reading isn't a diagnosis — blood pressure "
            "is usually assessed across multiple readings."
        ),
    },
    {
        "id": "resting-heart-rate",
        "title": "Normal resting heart rate",
        "text": (
            "A typical resting heart rate for adults is 60-100 beats per minute. "
            "Well-conditioned athletes can be lower (40s-50s) as a normal finding. "
            "Persistently very high or very low resting rates, especially with "
            "symptoms like dizziness or chest discomfort, are worth discussing "
            "with a doctor."
        ),
    },
    {
        "id": "spo2-normal",
        "title": "Normal pulse oximetry (SpO2)",
        "text": (
            "A normal SpO2 (blood oxygen saturation) reading is typically 95-100% "
            "for a healthy person at sea level. Readings persistently below 92% "
            "generally warrant medical evaluation, especially alongside symptoms "
            "like shortness of breath."
        ),
    },
    {
        "id": "troponin-basics",
        "title": "What troponin measures",
        "text": (
            "Troponin is a protein released into the blood when heart muscle is "
            "damaged. It's commonly used to help evaluate for a heart attack. "
            "Reference ranges vary by lab and assay, so 'normal' is defined by the "
            "specific lab that ran the test rather than one universal number."
        ),
    },
    {
        "id": "cardiac-output-basics",
        "title": "What cardiac output measures",
        "text": (
            "Cardiac output is the volume of blood the heart pumps per minute "
            "(heart rate x stroke volume), typically expressed in litres per "
            "minute. A commonly cited normal resting range for adults is roughly "
            "4-8 L/min, though it varies with body size, fitness and activity."
        ),
    },
    {
        "id": "heart-healthy-diet",
        "title": "General heart-healthy diet principles",
        "text": (
            "Commonly recommended heart-healthy eating patterns emphasize "
            "vegetables, fruits, whole grains, lean proteins and healthy fats "
            "(like olive oil and nuts), while limiting sodium, added sugar, and "
            "saturated/trans fats. The Mediterranean and DASH diets are two "
            "well-studied examples. Specific dietary changes should be discussed "
            "with a doctor or dietitian, especially alongside existing conditions "
            "or medications."
        ),
    },
    {
        "id": "exercise-general-guidance",
        "title": "General physical activity guidance",
        "text": (
            "Common general guidance for adults is about 150 minutes of "
            "moderate-intensity aerobic activity per week (e.g. brisk walking), "
            "plus muscle-strengthening activity on 2 or more days a week. Anyone "
            "with a known heart condition should get personalized guidance from "
            "their doctor before starting or changing an exercise routine."
        ),
    },
    {
        "id": "medication-adherence",
        "title": "Why medication adherence matters",
        "text": (
            "Taking prescribed medication as directed — right dose, right "
            "timing, not stopping early without medical advice — is one of the "
            "most effective ways to keep a chronic condition (like hypertension "
            "or diabetes) under control. Missed doses or early stopping are a "
            "common, preventable cause of a condition worsening."
        ),
    },
    {
        "id": "when-to-seek-emergency-care",
        "title": "When cardiac symptoms need emergency care",
        "text": (
            "Sudden chest pain or pressure, pain spreading to the arm/jaw/back, "
            "shortness of breath, sudden severe dizziness, or fainting should be "
            "treated as a possible emergency — call local emergency services "
            "rather than waiting for a routine appointment. This knowledge base "
            "is for general reference only and is not a substitute for emergency "
            "care or a clinician's judgment."
        ),
    },
]
