"""
data_source.py — fetch and format blog posts from JSONPlaceholder API.
"""
from __future__ import annotations

import logging

import requests

from .schemas import Post

log = logging.getLogger(__name__)

API_URL = "https://jsonplaceholder.typicode.com/posts"


def fetch_posts(limit: int = 10) -> list[Post]:
    """
    Fetch the first `limit` posts from JSONPlaceholder.
    Raises on network failure.
    """
    log.info("Fetching %d posts from %s", limit, API_URL)
    response = requests.get(API_URL, timeout=10)
    response.raise_for_status()

    raw_posts = response.json()[:limit]
    posts = [Post(**p) for p in raw_posts]
    log.info("Fetched %d posts successfully", len(posts))
    return posts
