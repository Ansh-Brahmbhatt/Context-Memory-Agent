from app.config import settings


def test_default_models_are_configured():
    assert settings.openai_model
    assert settings.embedding_model == "text-embedding-3-small"
