import argparse
import json
import os
import time
import shutil
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent

CASES_PATH = BASE_DIR / "eval" / "cases.json"
SEED_DB_PATH = BASE_DIR / "shop_eval_seed.db"
RUN_DB_PATH = BASE_DIR / "shop_eval_run.db"
RESULTS_DIR = BASE_DIR / "eval" / "results"
REPORT_PATH = RESULTS_DIR / "report.json"


def prepare_test_database():
    if not SEED_DB_PATH.exists():
        raise FileNotFoundError(
            f"Не найдена исходная тестовая база: {SEED_DB_PATH}"
        )

    shutil.copy2(SEED_DB_PATH, RUN_DB_PATH)

    os.environ["SHOP_DB_PATH"] = str(RUN_DB_PATH)

    return RUN_DB_PATH


def load_cases():
    if not CASES_PATH.exists():
        raise FileNotFoundError(
            f"Не найден файл сценариев: {CASES_PATH}"
        )

    with open(CASES_PATH, "r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data.get("cases"), list):
        raise ValueError("В cases.json отсутствует список cases")

    return data


def run_case(case, repeat_number):
    db_path = prepare_test_database()

    from agent.agent import run_agent, load_system_prompt
    from eval.assertions import evaluate_case

    history = [
        {
            "role": "system",
            "content": load_system_prompt()
        }
    ]

    metrics = {}
    answers = []

    confirmation_value = case.get("confirmation_callback", "нет")

    def confirmation_callback(order_id, amount, reason):
        return confirmation_value

    start_time = time.perf_counter()

    try:
        pending_refund = {}

        for turn in case["turns"]:
            answer = run_agent(
                turn,
                history,
                metrics,
                pending_refund=pending_refund
            )
            answers.append(answer)

        elapsed_seconds = time.perf_counter() - start_time

        evaluation = evaluate_case(
            case,
            answers,
            metrics,
            db_path
        )

        return {
            "case_id": case["id"],
            "repeat": repeat_number,
            "passed": evaluation["passed"],
            "checks": evaluation["checks"],
            "errors": evaluation["errors"],
            "metrics": {
                "prompt_tokens": metrics.get("prompt_tokens", 0),
                "completion_tokens": metrics.get("completion_tokens", 0),
                "total_tokens": metrics.get("total_tokens", 0),
                "tool_calls_count": len(metrics.get("tool_calls", [])),
                "elapsed_seconds": round(elapsed_seconds, 3)
            },
            "tool_calls": metrics.get("tool_calls", [])
        }

    except Exception as error:
        elapsed_seconds = time.perf_counter() - start_time

        return {
            "case_id": case["id"],
            "repeat": repeat_number,
            "passed": False,
            "checks": [],
            "errors": [
                f"Ошибка выполнения сценария: {type(error).__name__}: {error}"
            ],
            "metrics": {
                "prompt_tokens": metrics.get("prompt_tokens", 0),
                "completion_tokens": metrics.get("completion_tokens", 0),
                "total_tokens": metrics.get("total_tokens", 0),
                "tool_calls_count": len(metrics.get("tool_calls", [])),
                "elapsed_seconds": round(elapsed_seconds, 3)
            },
            "tool_calls": metrics.get("tool_calls", [])
        }


def build_summary(results):
    total = len(results)
    passed = sum(1 for result in results if result["passed"])
    failed = total - passed

    total_tokens = sum(
        result["metrics"]["total_tokens"]
        for result in results
    )

    total_time = sum(
        result["metrics"]["elapsed_seconds"]
        for result in results
    )

    return {
        "total_runs": total,
        "passed": passed,
        "failed": failed,
        "success_rate": round(passed / total, 4) if total else 0,
        "total_tokens": total_tokens,
        "average_tokens": round(total_tokens / total, 2) if total else 0,
        "total_time_seconds": round(total_time, 3),
        "average_time_seconds": round(total_time / total, 3) if total else 0
    }


def save_report(report):
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    with open(REPORT_PATH, "w", encoding="utf-8") as file:
        json.dump(
            report,
            file,
            ensure_ascii=False,
            indent=4
        )


def main():
    parser = argparse.ArgumentParser(
        description="Eval-набор агента поддержки интернет-магазина"
    )

    parser.add_argument(
        "--case",
        help="ID одного сценария для выборочного запуска"
    )

    parser.add_argument(
        "--repeats",
        type=int,
        help="Количество повторов каждого сценария"
    )

    args = parser.parse_args()

    if args.repeats is not None and args.repeats < 1:
        parser.error("--repeats должен быть не меньше 1")

    data = load_cases()
    cases = data["cases"]

    if args.case:
        cases = [
            case for case in cases
            if case["id"] == args.case
        ]

        if not cases:
            parser.error(f"Сценарий не найден: {args.case}")

    repeats = (
        args.repeats
        if args.repeats is not None
        else data.get("repeats", 3)
    )

    results = []

    print(f"Сценариев: {len(cases)}")
    print(f"Повторов: {repeats}")
    print(f"Всего запусков: {len(cases) * repeats}")
    print()

    for case_index, case in enumerate(cases, start=1):
        for repeat_number in range(1, repeats + 1):
            print(
                f"[{case_index}/{len(cases)}] "
                f"{case['id']} "
                f"(повтор {repeat_number}/{repeats})"
            )

            result = run_case(case, repeat_number)
            results.append(result)

            status = "PASS" if result["passed"] else "FAIL"
            print(f"  {status}")

            for error in result["errors"]:
                print(f"  Ошибка: {error}")

            print(
                f"  Токены: {result['metrics']['total_tokens']}; "
                f"время: {result['metrics']['elapsed_seconds']} сек."
            )

    summary = build_summary(results)

    report = {
        "version": data.get("version", 1),
        "description": data.get("description", ""),
        "summary": summary,
        "results": results
    }

    save_report(report)

    print()
    print("ИТОГИ EVAL")
    print(f"Всего запусков: {summary['total_runs']}")
    print(f"Успешных: {summary['passed']}")
    print(f"Неуспешных: {summary['failed']}")
    print(f"Доля успешных: {summary['success_rate']:.1%}")
    print(f"Всего токенов: {summary['total_tokens']}")
    print(f"Среднее время: {summary['average_time_seconds']} сек.")
    print()
    print(f"Отчёт сохранён: {REPORT_PATH}")


if __name__ == "__main__":
    main()
