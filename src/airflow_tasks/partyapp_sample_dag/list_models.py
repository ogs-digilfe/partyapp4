from partyapp.db.base import Base
import partyapp.db.models

def list_models() -> None:
    print("list_models start", flush=True)
    print(f"table count = {len(Base.metadata.sorted_tables)}", flush=True)

    for table in Base.metadata.sorted_tables:
        print(f"📖 {table.name}", flush=True)
        for column in table.columns:
            print(f"   - {column.name} ({column.type})", flush=True)

    print("list_models end", flush=True)

if __name__ == '__main__':
    list_models()