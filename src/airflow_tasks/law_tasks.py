from partyapp.jobs.update_pipeline import update_all


def update_laws_task() -> None:
    """
    LAW更新タスク
    """
    update_all(debug=True)

if __name__ == '__main__':
    update_laws_task()
