"""Conversation languages: BCP-47 code (used by browser speech recognition) -> English name (used in prompts)."""

LANGUAGES: dict[str, str] = {
    "en-US": "English (US)",
    "en-GB": "English (UK)",
    "en-IN": "English (India)",
    "hi-IN": "Hindi",
    "ur-PK": "Urdu",
    "bn-IN": "Bengali",
    "pa-IN": "Punjabi",
    "mr-IN": "Marathi",
    "gu-IN": "Gujarati",
    "ta-IN": "Tamil",
    "te-IN": "Telugu",
    "kn-IN": "Kannada",
    "ml-IN": "Malayalam",
    "ar-SA": "Arabic",
    "es-ES": "Spanish",
    "es-MX": "Spanish (Mexico)",
    "fr-FR": "French",
    "de-DE": "German",
    "it-IT": "Italian",
    "pt-BR": "Portuguese (Brazil)",
    "pt-PT": "Portuguese",
    "nl-NL": "Dutch",
    "ru-RU": "Russian",
    "tr-TR": "Turkish",
    "pl-PL": "Polish",
    "id-ID": "Indonesian",
    "ja-JP": "Japanese",
    "ko-KR": "Korean",
    "zh-CN": "Chinese (Mandarin)",
}


def language_name(code: str) -> str:
    return LANGUAGES.get(code, code)


def is_english(code: str) -> bool:
    return code.lower().startswith("en")
