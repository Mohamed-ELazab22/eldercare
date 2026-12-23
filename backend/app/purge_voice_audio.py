"""Delete voice recordings kept longer than allowed (NFR-011).

The audio of a voice instruction is deleted 30 days after the instruction is approved or
rejected; the transcript and the versions stay. This also runs at every voice upload, so
the command is only needed on a server that receives no uploads for a while:

    python -m app.purge_voice_audio
"""

from app.adapters.storage import get_storage
from app.core.database import get_session_factory
from app.modules.instructions.voice import purge_expired_audio


def main() -> None:
    with get_session_factory()() as db:
        count = purge_expired_audio(db, get_storage())
    print(f"Deleted {count} expired voice recording file(s).")


if __name__ == "__main__":
    main()
