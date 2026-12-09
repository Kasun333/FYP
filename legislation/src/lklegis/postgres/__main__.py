"""PostgreSQL Constitution tools, deliberately separate from the HTML application."""
import argparse
from datetime import date
import json

from .store import MIGRATIONS, article_at, connect, import_bundle, migrate, prepare_bundle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate", help="Read-only validation of sources, intervals and engine agreement")
    commands.add_parser("migrate", help="Install versioned SQL schema")
    commands.add_parser("import", help="Validate and atomically import Constitution data only")
    commands.add_parser("status", help="Show imported dataset revisions and counts")
    query = commands.add_parser("at", help="Retrieve article wording for an incident date from PostgreSQL")
    query.add_argument("article")
    query.add_argument("date", type=date.fromisoformat)
    query.add_argument("--sub", nargs="+")
    query.add_argument("--revision")
    query.add_argument("--research", action="store_true", help="Include the provisional early summary chain")
    args = parser.parse_args()
    if args.command in {"validate", "import"}:
        bundle = prepare_bundle()
        if args.command == "validate":
            result = {"revision_id":bundle["revision_id"], "counts":bundle["header"]["counts"],
                      "coverage_checked_on":bundle["header"]["coverage_checked_on"], "valid":True}
        else:
            with connect() as conn:
                result = import_bundle(conn, bundle)
    else:
        with connect() as conn:
            if args.command == "migrate":
                migrate(conn)
                result = {"schema":"constitution", "migration":MIGRATIONS[-1][0]}
            elif args.command == "at":
                if args.research:
                    result = conn.execute("SELECT constitution.article_research_at(%s,%s::date,%s::text[],%s)",
                        (args.article,str(args.date),args.sub or [],args.revision)).fetchone()[0]
                else:
                    result = article_at(conn, args.article, args.date, args.sub, args.revision)
            else:
                result = [dict(zip(("revision_id","imported_at","coverage_checked_on","counts","active"), row))
                    for row in conn.execute("SELECT r.revision_id,r.imported_at,r.coverage_checked_on,r.counts,"
                        "a.revision_id IS NOT NULL FROM constitution.dataset_revision r LEFT JOIN "
                        "constitution.active_dataset a USING(revision_id) ORDER BY r.imported_at")]
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
