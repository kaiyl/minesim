def main() -> None:
    """Run the app: `mine-explainer` is the same as `streamlit run` on app.py."""
    import sys
    from pathlib import Path

    from streamlit.web import cli

    sys.argv = ["streamlit", "run", str(Path(__file__).with_name("app.py"))]
    sys.exit(cli.main())
