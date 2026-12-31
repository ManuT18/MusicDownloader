# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pruebas de comportamiento para importación de links de playlists y álbumes."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
from playlist_import import (
    clasificar_url,
    es_url_expandible,
    parsear_deezer_payload,
    parsear_spotify_embed_html,
    resolver_url_playlist,
)


def _spotify_embed_html(entity: dict) -> str:
    payload = {"props": {"pageProps": {"state": {"data": {"entity": entity}}}}}
    return (
        '<html><head></head><body>'
        f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(payload)}</script>'
        '</body></html>'
    )


class TestUrlClassification(unittest.TestCase):
    def test_classifies_supported_playlists_and_keeps_single_video_url_alone(self) -> None:
        self.assertEqual(clasificar_url("https://www.youtube.com/playlist?list=PL12345")["kind"], "ytdlp")
        self.assertEqual(clasificar_url("https://music.youtube.com/playlist?list=OLAK5uy_abc")["kind"], "ytdlp")
        self.assertEqual(clasificar_url("https://soundcloud.com/dj/sets/warm-up")["kind"], "ytdlp")
        self.assertEqual(clasificar_url("https://artist.bandcamp.com/album/night-drive")["kind"], "ytdlp")

        # Video individual con ?list= sigue descargando 1 solo tema
        self.assertIsNone(clasificar_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL12345"))
        self.assertFalse(es_url_expandible("https://www.youtube.com/watch?v=dQw4w9WgXcQ"))

        self.assertEqual(
            clasificar_url("https://www.deezer.com/es/playlist/908622995"),
            {"kind": "deezer", "type": "playlist", "id": "908622995", "url": "https://www.deezer.com/es/playlist/908622995"},
        )
        self.assertEqual(
            clasificar_url("https://open.spotify.com/intl-es/playlist/37i9dQZF1DXcBWIGoYBM5M?si=abc"),
            {
                "kind": "spotify",
                "type": "playlist",
                "id": "37i9dQZF1DXcBWIGoYBM5M",
                "url": "https://open.spotify.com/intl-es/playlist/37i9dQZF1DXcBWIGoYBM5M?si=abc",
            },
        )
        self.assertEqual(clasificar_url("https://open.spotify.com/track/4uLU6hMCjMI75M1A2tKUQC")["type"], "track")

        # Apple Music no se agrega (pedido del usuario)
        self.assertIsNone(clasificar_url("https://music.apple.com/ar/playlist/top-100/pl.123"))


class TestPlaylistParsers(unittest.TestCase):
    def test_parsear_spotify_embed_playlist_album_track_and_limit_warning(self) -> None:
        html_pl = _spotify_embed_html(
            {
                "type": "playlist",
                "name": "DJ Warm Up",
                "trackList": [
                    {"title": "One More Time", "subtitle": "Daft Punk"},
                    {"title": "Delilah", "subtitle": "Fred again..\xa0"},
                ],
            }
        )
        res = parsear_spotify_embed_html(html_pl)
        self.assertEqual(res["title"], "DJ Warm Up")
        self.assertEqual(res["queries"], ["Daft Punk - One More Time", "Fred again.. - Delilah"])
        self.assertEqual(res["warning"], "")

        html_track = _spotify_embed_html(
            {
                "type": "track",
                "name": "Beat It",
                "artists": [{"name": "Michael Jackson"}],
            }
        )
        res_t = parsear_spotify_embed_html(html_track)
        self.assertEqual(res_t["queries"], ["Michael Jackson - Beat It"])

        html_100 = _spotify_embed_html(
            {
                "type": "playlist",
                "name": "Grande",
                "trackList": [{"title": f"Song {i}", "subtitle": "Artist"} for i in range(100)],
            }
        )
        res_100 = parsear_spotify_embed_html(html_100)
        self.assertEqual(len(res_100["queries"]), 100)
        self.assertIn("100", res_100["warning"])

        with self.assertRaises(ValueError):
            parsear_spotify_embed_html("<html>sin next data</html>")

    def test_parsear_deezer_payload_playlist_album_and_track(self) -> None:
        pl = {
            "title": "House Classics",
            "tracks": {
                "data": [
                    {"title": "One More Time", "artist": {"name": "Daft Punk"}},
                    {"title": "Losing It", "artist": {"name": "FISHER"}},
                ],
                "next": "https://api.deezer.com/playlist/1/tracks?index=2",
            },
        }
        queries, next_url, title = parsear_deezer_payload(pl, "playlist")
        self.assertEqual(title, "House Classics")
        self.assertEqual(queries, ["Daft Punk - One More Time", "FISHER - Losing It"])
        self.assertEqual(next_url, "https://api.deezer.com/playlist/1/tracks?index=2")

        tr = {"title": "Beat It", "artist": {"name": "Michael Jackson"}}
        self.assertEqual(parsear_deezer_payload(tr, "track")[0], ["Michael Jackson - Beat It"])

    def test_resolver_url_playlist_rejects_ssrf_next_url_for_deezer(self) -> None:
        def fake_fetch(url: str, *, accept: str = "") -> str:
            return json.dumps(
                {
                    "title": "Safe",
                    "tracks": {
                        "data": [{"title": "Track 1", "artist": {"name": "Artist 1"}}],
                        "next": "https://evil.example.com/steal",
                    },
                }
            )

        res = resolver_url_playlist("https://www.deezer.com/playlist/12345", fetch_text=fake_fetch)
        self.assertEqual(res["queries"], ["Artist 1 - Track 1"])

    def test_resolver_ytdlp_flat_playlist_extracts_queries(self) -> None:
        fake_info = {
            "title": "Mi Set",
            "entries": [
                {"title": "Soda Stereo - De Música Ligera", "channel": "SodaStereoVEVO", "url": "https://youtu.be/1"},
                {"title": "One More Time", "uploader": "Daft Punk - Topic", "url": "https://youtu.be/2"},
                None,
                {"title": "[Deleted video]", "url": "https://youtu.be/3"},
            ],
        }
        with patch("playlist_import._extraer_flat_ytdlp", return_value=fake_info):
            res = resolver_url_playlist("https://www.youtube.com/playlist?list=PL999")
        self.assertEqual(res["title"], "Mi Set")
        self.assertEqual(
            res["queries"],
            ["Soda Stereo - De Música Ligera", "Daft Punk - One More Time"],
        )

    def test_app_add_songs_expands_playlist_and_applies_genre(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            api = app.Api(Path(td))
            fake_pl = {
                "source": "spotify",
                "title": "Warm Up",
                "queries": ["Daft Punk - One More Time", "Fisher - Losing It"],
                "warning": "Spotify público devuelve hasta ~100 temas.",
            }
            with patch.object(app, "resolver_url_playlist", return_value=fake_pl):
                res = api.add_songs(
                    "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M\n"
                    "Daft Punk - One More Time\n"
                    "Blur - Song 2",
                    genre="House",
                )
            self.assertTrue(res["ok"])
            self.assertEqual(res["added"], 3)
            self.assertEqual(res["duplicates"], 1)
            self.assertEqual(len(res["warnings"]), 1)
            items = api.get_state()["items"]
            self.assertTrue(all(it["genre"] == "House" for it in items))


if __name__ == "__main__":
    unittest.main()
