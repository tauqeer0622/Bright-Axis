import os
import random
import asyncio
import discord

from dotenv import load_dotenv
from openai import AsyncOpenAI

load_dotenv()

# ==========================================
# OPENAI SETUP
# ==========================================

openai_client = AsyncOpenAI(
    api_key=os.getenv("OPENAI_API_KEY")
)

# ==========================================
# ENV VARIABLES
# ==========================================

TOKEN = os.getenv("DISCORD_TOKEN")
CONTROL_SERVER_ID = int(os.getenv("CONTROL_SERVER_ID"))
CONTROL_CHANNEL_ID = int(os.getenv("CONTROL_CHANNEL_ID"))
MAIN_SERVER_ID = int(os.getenv("MAIN_SERVER_ID"))

# ==========================================
# ALLOWED SERVERS / CHANNELS
# ==========================================

ALLOWED_SERVER_IDS = [
    int(server_id)
    for server_id in os.getenv("ALLOWED_SERVER_IDS").split(",")
]

ALLOWED_CHANNEL_IDS = [
    int(channel_id)
    for channel_id in os.getenv("ALLOWED_CHANNEL_IDS").split(",")
]

# ==========================================
# DISCORD CLIENT
# ==========================================

client = discord.Client()

# ==========================================
# GLOBAL STATE
# ==========================================

pending_replies = {}
active_user_threads = {}
conversation_memory = {}

MAX_ACTIVE_TASKS = 20

# ==========================================
# KEYWORD FILTERS
# ==========================================

MAIN_SERVER_KEYWORDS = [
    "ai",
    "python",
    "discord",
    "discord.py",
    "bot",
    "crypto",
    "bitcoin",
    "help",
    "hey"
]

OTHER_SERVER_KEYWORDS = [
    "urgent",
    "important"
]

# ==========================================
# READY EVENT
# ==========================================

@client.event
async def on_ready():
    print(f"Logged in as {client.user}")
    print("Discord command center running")

# ==========================================
# HUMAN-LIKE TYPING DELAY
# ==========================================

async def human_typing_delay(channel, text):

    text_length = len(text)

    delay = min(
        max(text_length / 8, 3),
        15
    )

    delay += random.uniform(0.5, 2)

    async with channel.typing():
        await asyncio.sleep(delay)

# ==========================================
# GENERATE AI REPLY
# ==========================================

async def generate_ai_reply(user_id, user_message):

    try:

        previous_memory = conversation_memory.get(user_id, [])

        response = await openai_client.chat.completions.create(

            model="gpt-4o",

            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are casually chatting on Discord "
                        "like a real person. "
                        "Keep replies short and natural. "
                        "Use very little punctuation. "
                        "Avoid sounding like an AI assistant. "
                        "Use lowercase casually sometimes."
                    )
                },

                *previous_memory,

                {
                    "role": "user",
                    "content": user_message
                }
            ]
        )

        ai_reply = response.choices[0].message.content

        # Store conversation memory

        previous_memory.append({
            "role": "user",
            "content": user_message
        })

        previous_memory.append({
            "role": "assistant",
            "content": ai_reply
        })

        # Keep recent context only

        conversation_memory[user_id] = previous_memory[-10:]

        return ai_reply

    except Exception as error:

        print(f"OpenAI Error: {error}")

        return "lemme check that"

# ==========================================
# AI AUTO SEND TASK
# ==========================================

async def ai_auto_send(thread_id):

    try:

        # Wait before auto-send

        await asyncio.sleep(30)

        state = pending_replies.get(thread_id)

        if state is None:
            return

        if state["resolved"]:
            return

        state["resolved"] = True

        source_channel = state["source_channel"]
        ai_reply = state["ai_reply"]

        print("AI auto-send triggered")

        await human_typing_delay(
            source_channel,
            ai_reply
        )

        try:

            print(
                f"Sending AI reply to: "
                f"{source_channel}"
            )

            await source_channel.send(ai_reply)

            print("Send completed")

        except Exception as error:

            print(
                f"Discord Send Error: {error}"
            )

        # Cleanup

        pending_replies.pop(thread_id, None)

    except asyncio.CancelledError:

        print(
            "AI auto-send cancelled "
            "by manual override"
        )

# ==========================================
# MAIN MESSAGE EVENT
# ==========================================

@client.event
async def on_message(message):

    # Ignore own messages outside threads

    if (
        message.author == client.user
        and not isinstance(message.channel, discord.Thread)
    ):
        return

    # ======================================
    # MANUAL OVERRIDE
    # ======================================

    if (
        message.author == client.user
        and isinstance(message.channel, discord.Thread)
    ):

        if (
            message.channel.id in pending_replies
            and not message.content.startswith("📩 User said:")
        ):

            state = pending_replies[
                message.channel.id
            ]

            # Cancel AI task

            state["llm_task"].cancel()

            if state["resolved"]:
                return

            if not message.content.strip():
                return

            source_channel = state[
                "source_channel"
            ]

            state["resolved"] = True

            print(
                "Forwarding manual reply..."
            )

            await human_typing_delay(
                source_channel,
                message.content
            )

            try:

                await source_channel.send(
                    message.content
                )

                print(
                    "Manual reply forwarded"
                )

            except Exception as error:

                print(
                    f"Discord Send Error: {error}"
                )

            # Cleanup

            pending_replies.pop(
                message.channel.id,
                None
            )

        return

    # ======================================
    # IGNORE EMPTY MESSAGES
    # ======================================

    if not message.content.strip():
        return

    # ======================================
    # IGNORE CONTROL SERVER
    # ======================================

    if message.guild.id == CONTROL_SERVER_ID:
        return

    # ======================================
    # SERVER FILTER
    # ======================================

    if message.guild.id not in ALLOWED_SERVER_IDS:

        print(
            f"Ignored server: "
            f"{message.guild}"
        )

        return

    # ======================================
    # CHANNEL FILTER
    # ======================================

    if message.channel.id not in ALLOWED_CHANNEL_IDS:

        print(
            f"Ignored channel: "
            f"{message.channel}"
        )

        return

    # ======================================
    # KEYWORD FILTERING
    # ======================================

    message_text = message.content.lower()

    if message.guild.id == MAIN_SERVER_ID:
        keywords = MAIN_SERVER_KEYWORDS
    else:
        keywords = OTHER_SERVER_KEYWORDS

    if not any(
        keyword in message_text
        for keyword in keywords
    ):

        print(
            f"Message ignored "
            f"from {message.guild}"
        )

        return

    # ======================================
    # RATE LIMIT SAFETY
    # ======================================

    if len(pending_replies) >= MAX_ACTIVE_TASKS:

        print("Too many active tasks")

        return

    # ======================================
    # LOG MESSAGE
    # ======================================

    print("-----------")
    print(f"Server : {message.guild}")
    print(f"Channel: {message.channel}")
    print(f"Author : {message.author}")
    print(f"Message: {message.content}")

    # ======================================
    # CONTROL CHANNEL
    # ======================================

    control_channel = client.get_channel(
        CONTROL_CHANNEL_ID
    )

    # ======================================
    # GENERATE AI RESPONSE
    # ======================================

    print("Generating AI reply...")

    ai_reply = await generate_ai_reply(
        str(message.author.id),
        message.content
    )

    print(f"AI Reply: {ai_reply}")

    # ======================================
    # SEND TO CONTROL CENTER
    # ======================================

    starter_message = await control_channel.send(
        f"""
📍 Source: {message.guild} → #{message.channel}

👤 From: {message.author}

💬 Message:
{message.content}

🤖 AI Reply:
{ai_reply}

─────────────────────────

⏳ Auto-sending in 30s unless you override.
"""
    )

    # ======================================
    # THREAD MANAGEMENT
    # ======================================

    user_id = str(message.author.id)

    # Reuse existing thread

    if user_id in active_user_threads:

        thread_id = active_user_threads[user_id]

        thread = await client.fetch_channel(
            thread_id
        )

        await thread.send(
            f"📩 User said:\n{message.content}"
        )

    # Create new thread

    else:

        thread = await starter_message.create_thread(
            name=f"{message.author}"
        )

        active_user_threads[user_id] = thread.id

    # ======================================
    # START AI AUTO SEND TASK
    # ======================================

    task = asyncio.create_task(
        ai_auto_send(thread.id)
    )

    # ======================================
    # STORE TASK STATE
    # ======================================

    pending_replies[thread.id] = {
        "source_channel": message.channel,
        "resolved": False,
        "ai_reply": ai_reply,
        "llm_task": task
    }

    print(f"Thread active: {thread.name}")

# ==========================================
# RUN BOT
# ==========================================

client.run(TOKEN)