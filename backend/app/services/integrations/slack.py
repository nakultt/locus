"""
Slack Integration Service
LangChain tools for reading and writing Slack.

Tools are built as closures over the caller's credentials. Nothing is stored at
module level: tool objects are shared across requests, so a module global would
let one user's agent execute with another user's token.

Two tokens are used:
  - bot token  (xoxb-) posts messages and reads channels the bot has joined
  - user token (xoxp-) searches history; bot tokens cannot call search.messages
"""

import logging
from datetime import UTC, datetime, timedelta

import httpx
from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, Field
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

logger = logging.getLogger(__name__)


# ============== Input schemas ==============

class SendMessageInput(BaseModel):
    channel: str = Field(default="general", description="Channel name (with or without #) or channel ID")
    message: str = Field(description="Message content to send")


class PostUpdateInput(BaseModel):
    channel: str = Field(description="Channel name (with or without #)")
    title: str = Field(description="Update title/heading")
    content: str = Field(description="Update content/body")


class ReadChannelInput(BaseModel):
    channel: str = Field(description="Channel name (with or without #)")
    limit: int = Field(default=20, description="How many recent messages to read (max 100)")


class ReadThreadInput(BaseModel):
    channel: str = Field(description="Channel name (with or without #)")
    thread_ts: str = Field(description="Timestamp of the thread's parent message")


class SearchInput(BaseModel):
    query: str = Field(description="Search terms, e.g. a ticket key or topic")
    count: int = Field(default=10, description="Maximum matches to return (max 20)")


# ============== Search for context ==============

async def search_messages(
    queries: list[str],
    user_token: str,
    *,
    since: datetime | None = None,
    limit: int = 10,
) -> tuple[list[dict], list[str], str | None]:
    """
    Search history for what people said, for the record of a piece of work.

    Returns the matches, the queries tried, and why it failed if any of it did.
    A caller must not treat a failed search as having read anything.
    """
    matches: list[dict] = []
    tried: list[str] = []
    seen: set[str] = set()
    failure: str | None = None

    # Narrow server-side so the 5-result cap is spent on new messages rather
    # than on history already in the cache. `after:` excludes the named day,
    # so it is set one day before the cutoff; the precise filter is the `ts`
    # comparison below.
    after_operator = ""
    if since is not None:
        after_operator = f" after:{(since - timedelta(days=1)).strftime('%Y-%m-%d')}"

    async with httpx.AsyncClient(timeout=30.0) as client:
        for query in queries:
            # Queries are ordered precise -> broad. Once enough distinct
            # threads are found, stop: later queries only add noise and burn
            # rate limit (Slack search is Tier 2, ~20/min).
            if len(matches) >= limit:
                break

            tried.append(query)

            try:
                response = await client.get(
                    "https://slack.com/api/search.messages",
                    headers={"Authorization": f"Bearer {user_token}"},
                    params={
                        "query": f"{query}{after_operator}",
                        "count": 5,
                        "sort": "timestamp",
                    },
                )
                payload = response.json()

                if not payload.get("ok"):
                    failure = payload.get("error") or "unknown"
                    if failure in ("missing_scope", "not_allowed_token_type"):
                        logger.warning(
                            "Slack search rejected (%s). The user token needs "
                            "the search:read scope.", failure,
                        )
                        break
                    continue

                for match in (payload.get("messages") or {}).get("matches") or []:
                    permalink = match.get("permalink", "")
                    if not permalink or permalink in seen:
                        continue

                    try:
                        posted = float(match.get("ts") or 0)
                    except (TypeError, ValueError):
                        posted = 0.0
                    # `after:` only narrows to the day. Drop anything at or
                    # before the exact watermark -- it is already cached, and
                    # recording it again would duplicate the message. A match
                    # with an unreadable ts is kept: a duplicate is recoverable
                    # in a way a silently dropped message is not.
                    if since is not None and posted and posted <= since.timestamp():
                        continue

                    # A bot posted it, so it is not team discussion.
                    #
                    # The search runs on the *user's* token and sees the whole
                    # channel, Locus's own notifications included -- and those
                    # name the repo and the ticket, so they match better than
                    # the human conversation the search exists to find. Cached
                    # as "prior discussion" they are handed to the authoring
                    # model as background, and it answers them: the QA brief
                    # Locus wrote for a different pull request reads exactly
                    # like a task list. The same discriminator the QA loop
                    # already uses to know a tester's reply from its own post.
                    if match.get("bot_id"):
                        continue

                    # It also sees the person's private conversations, and what
                    # it finds goes to reviewers, a shared document and the
                    # coding agent's model. Those stay where they are.
                    channel = match.get("channel") or {}
                    if channel.get("is_im") or channel.get("is_mpim"):
                        continue

                    seen.add(permalink)
                    matches.append({
                        "channel": channel.get("name") or "unknown",
                        "participant": match.get("username") or match.get("user"),
                        "text": match.get("text") or "",
                        "permalink": permalink,
                        "query": query,
                        "at": posted,
                    })
            except Exception as e:
                failure = str(e) or type(e).__name__
                logger.debug("Slack query %r failed: %s", query, e)
                continue

    return matches, tried, failure


# ============== Helpers ==============

def _resolve_channel_id(client: WebClient, channel: str, cache: dict[str, str]) -> str | None:
    """Map a channel name to its ID, caching the lookup for this tool set."""
    channel = channel.lstrip("#")

    # Already an ID.
    if channel.startswith(("C", "G", "D")) and channel.isupper():
        return channel

    if channel in cache:
        return cache[channel]

    cursor = None
    while True:
        result = client.conversations_list(
            types="public_channel,private_channel", limit=200, cursor=cursor
        )
        for ch in result.get("channels", []):
            cache[ch["name"]] = ch["id"]
        if channel in cache:
            return cache[channel]

        cursor = result.get("response_metadata", {}).get("next_cursor")
        if not cursor:
            return None


def _build_user_resolver(client: WebClient):
    """
    Return a function mapping user IDs to display names.

    The whole user list is fetched once and cached. Calling users.info per
    message exhausts the rate limit quickly on any busy channel.
    """
    cache: dict[str, str] = {}
    loaded = False

    def resolve(user_id: str) -> str:
        nonlocal loaded
        if not user_id:
            return "unknown"
        if not loaded:
            try:
                cursor = None
                while True:
                    result = client.users_list(limit=200, cursor=cursor)
                    for member in result.get("members", []):
                        profile = member.get("profile", {})
                        cache[member["id"]] = (
                            profile.get("display_name")
                            or profile.get("real_name")
                            or member.get("name", member["id"])
                        )
                    cursor = result.get("response_metadata", {}).get("next_cursor")
                    if not cursor:
                        break
            except SlackApiError as e:
                logger.warning("Could not load Slack user list: %s", e)
            loaded = True
        return cache.get(user_id, user_id)

    return resolve


# ============== Tool factory ==============

def get_slack_tools(bot_token: str, user_token: str = "") -> list[BaseTool]:
    """
    Build Slack tools bound to one user's credentials.

    Args:
        bot_token: Bot token (xoxb-) for posting and channel reads
        user_token: User token (xoxp-) for search. Without it, the search tool
            is not offered at all, so the agent cannot try and silently fail.

    Returns:
        LangChain tools closed over these credentials.
    """
    if not bot_token:
        return []

    client = WebClient(token=bot_token)
    channel_cache: dict[str, str] = {}
    resolve_user = _build_user_resolver(client)

    @tool("slack_send_message", args_schema=SendMessageInput)
    def slack_send_message(channel: str = "general", message: str = "") -> str:
        """Send a message to a Slack channel."""
        if not message:
            return "Error: message is empty."
        try:
            channel_id = _resolve_channel_id(client, channel, channel_cache)
            if not channel_id:
                return f"Error: channel #{channel.lstrip('#')} not found."

            response = client.chat_postMessage(channel=channel_id, text=message)
            return f"Message sent to #{channel.lstrip('#')} (ts {response['ts']})."
        except SlackApiError as e:
            return f"Error sending Slack message: {e.response.get('error', e)}"
        except Exception as e:
            return f"Error sending Slack message: {e}"

    @tool("slack_post_update", args_schema=PostUpdateInput)
    def slack_post_update(channel: str, title: str, content: str) -> str:
        """Post a formatted update with a heading to a Slack channel."""
        try:
            channel_id = _resolve_channel_id(client, channel, channel_cache)
            if not channel_id:
                return f"Error: channel #{channel.lstrip('#')} not found."

            blocks = [
                {"type": "header", "text": {"type": "plain_text", "text": title}},
                {"type": "section", "text": {"type": "mrkdwn", "text": content}},
            ]
            client.chat_postMessage(
                channel=channel_id, text=f"{title}\n{content}", blocks=blocks
            )
            return f"Update '{title}' posted to #{channel.lstrip('#')}."
        except SlackApiError as e:
            return f"Error posting update: {e.response.get('error', e)}"
        except Exception as e:
            return f"Error posting update: {e}"

    @tool("slack_list_channels")
    def slack_list_channels() -> str:
        """List Slack channels the workspace has, with member counts."""
        try:
            result = client.conversations_list(
                types="public_channel,private_channel", limit=100
            )
            channels = result.get("channels", [])
            if not channels:
                return "No channels found."

            lines = []
            for ch in channels:
                marker = "private" if ch.get("is_private") else "public"
                lines.append(
                    f"#{ch['name']} ({marker}, {ch.get('num_members', '?')} members)"
                )
            return "Slack channels:\n" + "\n".join(lines)
        except SlackApiError as e:
            return f"Error listing channels: {e.response.get('error', e)}"
        except Exception as e:
            return f"Error listing channels: {e}"

    @tool("slack_read_channel", args_schema=ReadChannelInput)
    def slack_read_channel(channel: str, limit: int = 20) -> str:
        """
        Read recent messages from a Slack channel.

        Use this to catch up on a discussion or find what a team said about a topic.
        """
        try:
            channel_id = _resolve_channel_id(client, channel, channel_cache)
            if not channel_id:
                return f"Error: channel #{channel.lstrip('#')} not found."

            result = client.conversations_history(
                channel=channel_id, limit=min(limit, 100)
            )
            messages = result.get("messages", [])
            if not messages:
                return f"No recent messages in #{channel.lstrip('#')}."

            lines = []
            for msg in reversed(messages):
                author = resolve_user(msg.get("user", ""))
                text = (msg.get("text", "") or "").replace("\n", " ")
                reply_count = msg.get("reply_count", 0)
                suffix = f" [{reply_count} replies, thread_ts={msg['ts']}]" if reply_count else ""
                lines.append(f"{author}: {text}{suffix}")

            return f"Recent messages in #{channel.lstrip('#')}:\n" + "\n".join(lines)
        except SlackApiError as e:
            error = e.response.get("error", str(e))
            if error == "not_in_channel":
                return (
                    f"Error: the bot is not a member of #{channel.lstrip('#')}. "
                    "Invite it to the channel first."
                )
            return f"Error reading channel: {error}"
        except Exception as e:
            return f"Error reading channel: {e}"

    @tool("slack_read_thread", args_schema=ReadThreadInput)
    def slack_read_thread(channel: str, thread_ts: str) -> str:
        """
        Read a full Slack thread, given its parent message timestamp.

        Get thread_ts from slack_read_channel or slack_search first.
        """
        try:
            channel_id = _resolve_channel_id(client, channel, channel_cache)
            if not channel_id:
                return f"Error: channel #{channel.lstrip('#')} not found."

            result = client.conversations_replies(channel=channel_id, ts=thread_ts)
            messages = result.get("messages", [])
            if not messages:
                return "Thread not found or empty."

            lines = [
                f"{resolve_user(m.get('user', ''))}: {(m.get('text', '') or '').replace(chr(10), ' ')}"
                for m in messages
            ]
            return f"Thread in #{channel.lstrip('#')}:\n" + "\n".join(lines)
        except SlackApiError as e:
            return f"Error reading thread: {e.response.get('error', e)}"
        except Exception as e:
            return f"Error reading thread: {e}"

    tools: list[BaseTool] = [
        slack_send_message,
        slack_post_update,
        slack_list_channels,
        slack_read_channel,
        slack_read_thread,
    ]

    # search.messages requires a user token. Only expose the tool when we have
    # one -- an agent offered a tool that always fails wastes turns on it.
    if user_token:
        search_client = WebClient(token=user_token)

        @tool("slack_search", args_schema=SearchInput)
        def slack_search(query: str, count: int = 10) -> str:
            """
            Search Slack message history across the workspace.

            Use this to find discussions about a ticket key, a PR, or any topic.
            """
            try:
                result = search_client.search_messages(
                    query=query, count=min(count, 20)
                )
                matches = result.get("messages", {}).get("matches", [])
                if not matches:
                    return f"No Slack messages found for '{query}'."

                lines = []
                for match in matches:
                    channel = match.get("channel", {}).get("name", "unknown")
                    author = match.get("username") or resolve_user(match.get("user", ""))
                    text = (match.get("text", "") or "").replace("\n", " ")[:300]
                    lines.append(f"#{channel} — {author}: {text}")

                return f"Slack results for '{query}':\n" + "\n".join(lines)
            except SlackApiError as e:
                error = e.response.get("error", str(e))
                if error == "missing_scope":
                    return (
                        "Error: the Slack user token is missing the search:read scope. "
                        "Reinstall the Slack app with that scope."
                    )
                return f"Error searching Slack: {error}"
            except Exception as e:
                return f"Error searching Slack: {e}"

        tools.append(slack_search)
    else:
        logger.info(
            "Slack connected without a user token; search tool disabled. "
            "Add a user token (xoxp-) to enable message search."
        )

    return tools


# ============== Direct calls ==============

API = "https://slack.com/api"


async def _call(token: str, method: str, **kwargs) -> dict:
    """
    One Web API call. Slack answers 200 to a refusal and puts the reason in the
    body, so it is raised here rather than read as an empty result.
    """
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            f"{API}/{method}", headers={"Authorization": f"Bearer {token}"}, **kwargs
        )
    if response.status_code == 429:
        wait = response.headers.get("Retry-After", "a few")
        raise RuntimeError(f"Slack rate limit; retry after {wait} seconds")
    payload = response.json()
    if not payload.get("ok"):
        raise RuntimeError(f"Slack refused the request: {payload.get('error', 'unknown')}")
    return payload


async def ids(bot_token: str, user_token: str) -> tuple[str | None, str | None]:
    """The member ids behind the tokens: the app's, and the person's."""
    found = []
    for token in (bot_token, user_token):
        found.append((await _call(token, "auth.test")).get("user_id") if token else None)
    return found[0], found[1]


async def answer(
    bot_token: str, user_token: str, channel: str, text: str, thread_ts: str | None = None
) -> None:
    """
    Answer where a message was written. The app is not in the person's own
    conversations, so there it goes out as the person.
    """
    body = {"channel": channel, "text": text}
    if thread_ts:
        body["thread_ts"] = thread_ts
    try:
        if not bot_token:
            raise RuntimeError("Slack refused the request: not_in_channel")
        await _call(bot_token, "chat.postMessage", json=body)
    except RuntimeError as e:
        elsewhere = "channel_not_found" in str(e) or "not_in_channel" in str(e)
        if not (user_token and elsewhere):
            raise
        await _call(user_token, "chat.postMessage", json=body)


async def written(user_token: str, query: str, since: float) -> list[dict]:
    """
    What a search of the person's own Slack finds that people wrote after
    `since` (Unix seconds), newest first.
    """
    # `after:` works in whole days and excludes the one it names, so ask for
    # earlier and apply the exact moment to each match.
    day = datetime.fromtimestamp(since, UTC) - timedelta(days=2)
    full = f"{query} after:{day:%Y-%m-%d}"
    found: list[dict] = []
    for page in range(1, 6):
        payload = await _call(
            user_token, "search.messages",
            data={"query": full, "count": 100, "sort": "timestamp", "page": page},
        )
        messages = payload.get("messages") or {}
        matches = messages.get("matches") or []
        for match in matches:
            channel = match.get("channel") or {}
            ts, channel_id = match.get("ts"), channel.get("id")
            if not (ts and channel_id) or match.get("bot_id") or float(ts) < since:
                continue
            link = match.get("permalink") or None
            thread = None
            if link and "thread_ts=" in link:
                thread = link.split("thread_ts=", 1)[1].split("&", 1)[0]
            found.append({
                "channel": channel_id,
                "place": channel.get("name") or None,
                "ts": ts,
                # A message that starts a thread names itself.
                "thread": thread if thread != ts else None,
                "who": match.get("user") or "",
                "name": match.get("username") or None,
                "text": match.get("text") or "",
                "link": link,
                "private": bool(channel.get("is_im")),
                "group": bool(channel.get("is_mpim")),
                "team": match.get("team"),
                "user_team": match.get("user_team"),
            })
        pages = (messages.get("paging") or {}).get("pages") or 1
        if not matches or page >= pages:
            break
    return found
