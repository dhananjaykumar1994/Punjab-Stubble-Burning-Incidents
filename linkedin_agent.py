#!/usr/bin/env python3
"""LinkedIn Posting Agent.

Drafts a LinkedIn post in your voice (from voice.md), lets you approve/edit/
regenerate it interactively, then publishes via the LinkedIn UGC Posts API.

Usage:
    python linkedin_agent.py "Your topic here"
    python linkedin_agent.py --profile   # prints your LinkedIn URN for .env setup
"""

import os
import sys
import argparse
import anthropic
import requests
from dotenv import load_dotenv

load_dotenv()

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
LINKEDIN_ACCESS_TOKEN = os.getenv("LINKEDIN_ACCESS_TOKEN")
LINKEDIN_PERSON_URN = os.getenv("LINKEDIN_PERSON_URN")

VOICE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voice.md")
LINKEDIN_UGC_URL = "https://api.linkedin.com/v2/ugcPosts"
LINKEDIN_PROFILE_URL = "https://api.linkedin.com/v2/me"


def load_voice_examples() -> str:
    if not os.path.exists(VOICE_FILE):
        sys.exit("Error: voice.md not found. Add example posts to voice.md before running.")
    with open(VOICE_FILE) as f:
        content = f.read().strip()
    if not content:
        sys.exit("Error: voice.md is empty. Add example posts so the AI can match your style.")
    return content


def draft_post(topic: str, voice_examples: str, feedback: str = "") -> str:
    if not ANTHROPIC_API_KEY:
        sys.exit("Error: ANTHROPIC_API_KEY not set in .env")

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    feedback_note = f"\n\nIncorporate this feedback: {feedback}" if feedback else ""

    response = client.messages.create(
        model="claude-opus-4-7",
        max_tokens=1024,
        system=(
            "You are a LinkedIn ghostwriter. Study the writing examples carefully and "
            "replicate the exact voice, tone, rhythm, formatting, and style — including "
            "line breaks, emoji usage, and hashtag placement. "
            "Output only the finished post text. No preamble, no quotes, no explanation."
        ),
        messages=[
            {
                "role": "user",
                "content": (
                    f"Here are examples of my LinkedIn writing:\n\n"
                    f"<examples>\n{voice_examples}\n</examples>\n\n"
                    f"Write a LinkedIn post about: {topic}"
                    f"{feedback_note}\n\n"
                    f"Match my voice exactly."
                ),
            }
        ],
    )
    return response.content[0].text.strip()


def fetch_profile() -> dict:
    if not LINKEDIN_ACCESS_TOKEN:
        sys.exit("Error: LINKEDIN_ACCESS_TOKEN not set in .env")
    headers = {
        "Authorization": f"Bearer {LINKEDIN_ACCESS_TOKEN}",
        "X-Restli-Protocol-Version": "2.0.0",
    }
    r = requests.get(LINKEDIN_PROFILE_URL, headers=headers, timeout=10)
    if r.status_code == 401:
        sys.exit("Error: LinkedIn token is invalid or expired. Generate a new access token.")
    r.raise_for_status()
    return r.json()


def publish_post(text: str) -> str:
    if not LINKEDIN_ACCESS_TOKEN:
        sys.exit("Error: LINKEDIN_ACCESS_TOKEN not set in .env")
    if not LINKEDIN_PERSON_URN:
        sys.exit(
            "Error: LINKEDIN_PERSON_URN not set in .env\n"
            "Run:  python linkedin_agent.py --profile  to find your URN."
        )

    headers = {
        "Authorization": f"Bearer {LINKEDIN_ACCESS_TOKEN}",
        "Content-Type": "application/json",
        "X-Restli-Protocol-Version": "2.0.0",
    }
    payload = {
        "author": LINKEDIN_PERSON_URN,
        "lifecycleState": "PUBLISHED",
        "specificContent": {
            "com.linkedin.ugc.ShareContent": {
                "shareCommentary": {"text": text},
                "shareMediaCategory": "NONE",
            }
        },
        "visibility": {
            "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"
        },
    }

    r = requests.post(LINKEDIN_UGC_URL, headers=headers, json=payload, timeout=15)

    if r.status_code == 201:
        return r.headers.get("x-restli-id", "unknown")
    if r.status_code == 401:
        sys.exit("Error: LinkedIn token is invalid or expired. Generate a new access token.")
    if r.status_code == 422:
        sys.exit(f"Error: LinkedIn rejected the post content.\nDetails: {r.text}")
    raise RuntimeError(f"LinkedIn API error {r.status_code}: {r.text}")


def edit_in_terminal(current_text: str) -> str:
    """Let the user paste a replacement post, ending with a line containing only END."""
    print(
        "\nPaste your edited post below.\n"
        "When done, enter a line containing only  END\n"
    )
    lines = []
    while True:
        line = input()
        if line.strip().upper() == "END":
            break
        lines.append(line)
    result = "\n".join(lines).strip()
    return result if result else current_text


def approval_loop(topic: str, voice_examples: str) -> None:
    print("\nGenerating draft...")
    draft = draft_post(topic, voice_examples)

    while True:
        print("\n" + "─" * 60)
        print("DRAFT POST")
        print("─" * 60)
        print(draft)
        print("─" * 60)
        print("\n  [A] Approve & publish")
        print("  [E] Edit manually")
        print("  [R] Regenerate  (optionally with feedback)")
        print("  [Q] Quit without publishing")
        choice = input("\n→ ").strip().lower()

        if choice == "a":
            print("\nPublishing to LinkedIn...")
            post_id = publish_post(draft)
            print(f"\nPublished! Post ID: {post_id}")
            print(f"View at: https://www.linkedin.com/feed/")
            break
        elif choice == "e":
            draft = edit_in_terminal(draft)
        elif choice == "r":
            feedback = input(
                "Feedback to guide the regeneration (press Enter to skip): "
            ).strip()
            print("\nRegenerating...")
            draft = draft_post(topic, voice_examples, feedback)
        elif choice == "q":
            print("Cancelled — nothing was published.")
            break
        else:
            print("Please enter A, E, R, or Q.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Draft and publish a LinkedIn post in your voice."
    )
    parser.add_argument(
        "topic",
        nargs="?",
        help="Topic or angle for the LinkedIn post",
    )
    parser.add_argument(
        "--profile",
        action="store_true",
        help="Fetch your LinkedIn profile and print your URN (for .env setup)",
    )
    args = parser.parse_args()

    if args.profile:
        print("Fetching LinkedIn profile...")
        profile = fetch_profile()
        first = profile.get("localizedFirstName", "")
        last = profile.get("localizedLastName", "")
        member_id = profile.get("id", "")
        print(f"\nName : {first} {last}")
        print(f"ID   : {member_id}")
        print(f"URN  : urn:li:person:{member_id}")
        print(f"\nAdd to .env:\n  LINKEDIN_PERSON_URN=urn:li:person:{member_id}")
        return

    if not args.topic:
        parser.print_help()
        sys.exit(1)

    voice_examples = load_voice_examples()
    approval_loop(args.topic, voice_examples)


if __name__ == "__main__":
    main()
