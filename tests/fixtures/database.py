"""Invented records used only in disposable test databases."""

import psycopg
from app.settings import Settings


def seed_games(settings: Settings) -> None:
    with psycopg.connect(**settings.connection_options(maintenance=True)) as connection:
        connection.execute(
            "INSERT INTO public.game (appid, title) VALUES (%s, %s)",
            (100, "Test Game"),
        )


def seed_promptfoo_game(settings: Settings) -> None:
    """A single authored smoke fixture, never inserted into a developer database."""
    with psycopg.connect(**settings.connection_options(maintenance=True)) as connection:
        connection.execute(
            "INSERT INTO public.game (appid, title, price) VALUES (%s, %s, %s)",
            (100, "Lootern Smoke Game", "19.99"),
        )
