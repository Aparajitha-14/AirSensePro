"""
Health Recommendation Engine (Section 25) + Respiratory Health Tips (Section 26).

Rule-based (AQI-category -> recommendation text), with a static knowledge
base for sensitive-group tips. All content here is general informational
guidance and explicitly NOT a substitute for professional medical advice.
"""

GENERAL_RECOMMENDATIONS = {
    "Good": [
        "Outdoor activities are generally favorable.",
        "Good day for outdoor exercise or ventilating indoor spaces.",
    ],
    "Moderate": [
        "Sensitive individuals should consider reducing prolonged or high-intensity outdoor activity.",
        "Air quality is acceptable for most people.",
    ],
    "Unhealthy for Sensitive Groups": [
        "Sensitive groups should reduce prolonged outdoor exertion.",
        "Consider keeping windows closed during peak pollution hours.",
    ],
    "Unhealthy": [
        "Consider reducing prolonged outdoor exposure.",
        "Sensitive groups should avoid outdoor exertion; general public should limit it.",
    ],
    "Very Unhealthy": [
        "Avoid unnecessary prolonged outdoor exposure.",
        "Use an air purifier indoors where available; keep windows closed.",
    ],
    "Hazardous": [
        "Avoid all outdoor physical activity.",
        "Remain indoors with air filtration if possible; consider a well-fitted mask if you must go outside.",
    ],
}

# For devices inside a room. The outdoor advice above does not fit them: when
# gas builds up indoors the answer is to let air in, not to close the windows.
INDOOR_RECOMMENDATIONS = {
    "Good": [
        "The air in this room is fresh. Nothing needs to change.",
        "Airing the room for a few minutes each day helps keep it that way.",
    ],
    "Moderate": [
        "Open a window or run an exhaust fan for 10 to 15 minutes.",
        "Look for a source, such as cooking, paint, cleaning sprays or a crowded room.",
    ],
    "Unhealthy for Sensitive Groups": [
        "Air the room now, and keep it open until the reading drops.",
        "Sensitive people should move to a better ventilated room.",
        "Stop using sprays, solvents, incense or anything that burns.",
    ],
    "Unhealthy": [
        "Leave the room and open its windows and doors.",
        "Turn off stoves, heaters and anything else that burns fuel, if it is safe to do so.",
        "Come back only once the reading has dropped.",
    ],
    "Very Unhealthy": [
        "Leave the room now and get to fresh air.",
        "Headache, dizziness, nausea or confusion can mean carbon monoxide poisoning. Call emergency services (112 in India).",
    ],
}
INDOOR_RECOMMENDATIONS["Hazardous"] = INDOOR_RECOMMENDATIONS["Very Unhealthy"]

RESPIRATORY_TIPS = {
    "Asthma": "Keep rescue inhalers accessible; monitor for increased symptoms as AQI rises.",
    "COPD": "Reduce outdoor exertion when AQI is Moderate or higher; watch for increased breathlessness.",
    "Allergic respiratory conditions": "Elevated PM and VOC levels can worsen allergic symptoms; consider indoor air filtration.",
    "General respiratory sensitivity": "Limit prolonged outdoor activity as AQI increases; stay hydrated.",
    "Children": "Children breathe more air relative to body weight; limit outdoor play when AQI is Unhealthy or higher.",
    "Older adults": "Older adults are more sensitive to pollution-related cardiovascular and respiratory strain; monitor conditions closely.",
}


def get_recommendations(risk_level: str, indoor: bool = False):
    table = INDOOR_RECOMMENDATIONS if indoor else GENERAL_RECOMMENDATIONS
    recs = table.get(risk_level, table["Moderate"])
    tips = list(RESPIRATORY_TIPS.values())
    return recs, tips
