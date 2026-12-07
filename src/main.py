import argparse
from collections.abc import Sequence
from pathlib import Path
from uuid import uuid4

from src.chat_session import build_chat_session
from src.configs.application.local import LocalConfig, load_local_config
from src.configs.config_dir import ConfigDir
from src.configs.trace.trace_config import load_trace_config
from src.harness.conversation import ApprovalRequest, Conversation
from src.harness.interrupt_handler import InterruptHandler
from src.harness.trace.phoenix import phoenix_server
from src.harness.trace.trace import tracing


def parse_config_dir(argv: Sequence[str] | None = None) -> ConfigDir:
    """The config dir from the command line; exits with a usage error if invalid."""
    parser = argparse.ArgumentParser(
        prog="python -m src.main",
        description="Assess a release of the system under test and chat about it.",
    )
    parser.add_argument(
        "--config-dir",
        type=Path,
        required=True,
        help="folder provided by the system under test, "
        "e.g. ../TeaStore_internal/.release-compass",
    )
    args = parser.parse_args(argv)
    try:
        return ConfigDir.open(args.config_dir)
    except FileNotFoundError as error:
        parser.error(str(error))


def main(argv: Sequence[str] | None = None) -> None:
    config_dir = parse_config_dir(argv)
    config = load_local_config(config_dir.application, config_dir.root)
    trace_config = load_trace_config(config.system.trace)
    with (
        phoenix_server(trace_config, config_dir.phoenix_log),
        tracing(trace_config),
    ):
        _run(config, config_dir.env_file)


def _run(config: LocalConfig, env_file: Path) -> None:
    session = build_chat_session(config, env_file)
    run_chat(
        Conversation(
            session.graph,
            thread_id=str(uuid4()),
            system_prompt=session.system_prompt,
            trace_metadata=session.trace_metadata,
        )
    )


def run_chat(conversation: Conversation) -> None:
    """Run the terminal conversation, asking for approvals whenever the graph pauses."""
    try:
        while True:
            user_input = input("You: ").strip()
            if not user_input:
                continue
            result = conversation.send(user_input)
            while result.approvals:
                result = conversation.resume(
                    {
                        request.interrupt_id: _ask_approval(request)
                        for request in result.approvals
                    }
                )
            print(f"Assistant: {result.reply}")
    except KeyboardInterrupt:
        pass


def _ask_approval(request: ApprovalRequest) -> bool:
    print(f"{request.question}\n")
    while True:
        try:
            return InterruptHandler.parse_cicd_approval(input("You: "))
        except ValueError as error:
            print(error)


if __name__ == "__main__":
    main()
