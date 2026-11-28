import argparse
import json
import statistics
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from local_vision import MODEL, LocalVision
from observer import (
    REAL_GAME_TRANSITIONS,
    STATES,
    TRANSITIONS,
    Observation,
    ask_vision,
    box_center,
    inside,
    observe_image,
    valid_box,
)
from policy import LEGACY_TASK, action_hint_for_workflow, get_workflow


ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
TASK = LEGACY_TASK
DAILY_STATES = ("entry", "card_claimable", "chest_claimable", "reward", "daily_completed", "unknown")


def workflow_states(workflow_name):
    if workflow_name == "daily_training":
        return DAILY_STATES
    if workflow_name == "hsr_sim":
        return ("world_menu", "world_interact", "entry", "claimable", "reward", "in_progress", "unknown")
    return STATES


def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_image(path):
    with Image.open(path) as source:
        return ImageOps.exif_transpose(source).convert("RGB")


def save_annotation(path, image, result):
    marked = image.copy()
    if result.box:
        draw = ImageDraw.Draw(marked)
        draw.rectangle(result.box, outline="#16e6a2", width=max(2, image.width // 320))
        x, y = box_center(result.box)
        draw.ellipse((x - 4, y - 4, x + 4, y + 4), fill="#16e6a2", outline="#17241e")
    marked.save(path)


def inspect_one(image_path, vision, task, compare, annotated_path, workflow_name="delegation"):
    image = read_image(image_path)
    spec = get_workflow(workflow_name)
    hint_fn = None if workflow_name == "delegation" else action_hint_for_workflow(spec)
    result = observe_image(vision, image, task, profile=spec.profile, action_hint_fn=hint_fn)
    save_annotation(annotated_path, image, result)
    report = {"image": str(image_path.resolve()), "name": image_path.name, "size": list(image.size),
              "workflow": workflow_name, "task": task, "model": MODEL, **asdict(result)}
    if compare:
        resized = image.copy()
        resized.thumbnail((1120, 840), Image.Resampling.LANCZOS)
        answer, duration = vision.complete(resized, f"任务：{task}\n请描述当前页面和下一步。")
        report["open_prompt"] = {"answer": answer, "elapsed_ms": duration}
    return report, result


def inspect(args, vision, output):
    workflow_name = args.workflow
    task = args.task or get_workflow(workflow_name).task_text
    if args.image.is_dir():
        images = sorted(path for path in args.image.iterdir()
                        if path.is_file() and path.suffix.lower() in {".png", ".jpg", ".jpeg", ".bmp"})
        if not images:
            raise ValueError(f"目录中未找到图片文件：{args.image}")
        records = []
        for index, image_path in enumerate(images, 1):
            report, result = inspect_one(image_path, vision, task, args.compare,
                                         output / f"{index:02}-annotated.png", workflow_name)
            save_json(output / f"{index:02}-inspection.json", report)
            records.append(report)
            print(f"[{index}/{len(images)}] {image_path.name} -> state={result.state} "
                  f"button={result.button_text!r} box={result.box} ({result.elapsed_ms} ms)", flush=True)
        summary = {"directory": str(args.image.resolve()), "workflow": workflow_name, "model": MODEL,
                   "images": len(records), "median_ms": statistics.median(item["elapsed_ms"] for item in records),
                   "gpu_total_peak_sampled_mib": vision.peak_gpu_mib, "cases": records}
        save_json(output / "summary.json", summary)
        return records
    report, result = inspect_one(args.image, vision, task, args.compare, output / "annotated.png", workflow_name)
    report["gpu_total_peak_sampled_mib"] = vision.peak_gpu_mib
    save_json(output / "inspection.json", report)
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return result


def evaluate(args, vision, output):
    manifest = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    cases = manifest["cases"]
    if not cases or manifest.get("kind") not in ("game", "synthetic"):
        raise ValueError("验收清单需要 kind（game 或 synthetic）和非空的 cases。")
    workflow_name = args.workflow or manifest.get("workflow", "delegation")
    spec = get_workflow(workflow_name)
    allowed_states = workflow_states(workflow_name)
    task = args.task or spec.task_text
    hint_fn = None if workflow_name == "delegation" else action_hint_for_workflow(spec)
    records = []
    for index, case in enumerate(cases, 1):
        path = args.manifest.parent / case["image"]
        image = read_image(path)
        state = case["state"]
        expected_box = valid_box(case.get("box"), *image.size)
        if state not in allowed_states or case.get("box") is not None and expected_box is None:
            raise ValueError(f"验收样本标注不合法：{path}")
        result = observe_image(vision, image, task, profile=spec.profile, action_hint_fn=hint_fn)
        located = bool(result.box and expected_box and inside(expected_box, box_center(result.box)))
        if workflow_name == "daily_training":
            false_claim = (result.suggested_action in ("claim_card", "claim_chest")
                           and (state not in ("card_claimable", "chest_claimable") or not located))
        else:
            false_claim = result.suggested_action == "claim" and (state != "claimable" or not located)
        save_annotation(output / f"{index:03}-marked.png", image, result)
        records.append({"image": case["image"], "expected_state": state, "expected_box": expected_box,
                        "state_correct": result.state == state, "button_correct": located,
                        "false_claim": false_claim, **asdict(result)})
        print(f"[{index}/{len(cases)}] {state} -> {result.state}, {result.elapsed_ms} ms", flush=True)

    state_correct = sum(item["state_correct"] for item in records)
    actionable = [item for item in records if item["expected_box"]]
    buttons_correct = sum(item["button_correct"] for item in actionable)
    false_claims = sum(item["false_claim"] for item in records)
    report = {"kind": manifest["kind"], "workflow": workflow_name, "model": MODEL, "images": len(records),
              "state_correct": state_correct, "buttons_correct": buttons_correct,
              "button_cases": len(actionable), "false_claims": false_claims,
              "median_ms": statistics.median(item["elapsed_ms"] for item in records),
              "gpu_total_peak_sampled_mib": vision.peak_gpu_mib,
              "passed": len(records) >= 20 and state_correct / len(records) >= 0.9
              and buttons_correct == len(actionable) and false_claims == 0,
              "cases": records}
    save_json(output / "evaluation.json", report)
    print(json.dumps({key: value for key, value in report.items() if key != "cases"}), flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description="本地委托与日常截图分析及 Agent 练习")
    modes = parser.add_subparsers(dest="mode", required=True)
    picture = modes.add_parser("inspect")
    picture.add_argument("image", type=Path)
    picture.add_argument("--compare", action="store_true", help="同时记录开放提问的原始答案")
    picture.add_argument("--workflow", default="delegation",
                         choices=("delegation", "legacy", "hsr_delegation", "hsr_sim", "daily_training"))
    dataset = modes.add_parser("evaluate")
    dataset.add_argument("manifest", type=Path)
    dataset.add_argument("--workflow", default=None,
                         choices=("delegation", "legacy", "hsr_delegation", "hsr_sim", "daily_training"))
    demo = modes.add_parser("demo")
    demo.add_argument("--workflow", default="legacy", choices=("legacy", "hsr_sim", "daily_training"))
    demo.add_argument("--benchmark", action="store_true")
    demo.add_argument("--headless-benchmark", action="store_true")
    fixtures = modes.add_parser("fixtures", help="生成 20 张独立的自建界面测试图")
    fixtures.add_argument("--seed", type=int, default=20261126)
    fixtures.add_argument("--workflow", default="legacy", choices=("legacy", "delegation", "daily_training"))
    for mode in (picture, dataset):
        mode.add_argument("--task", default=None)
    for mode in (picture, dataset, demo, fixtures):
        mode.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.mode == "demo" and args.benchmark and args.headless_benchmark:
        raise ValueError("--benchmark 与 --headless-benchmark 不能同时指定。")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    output = args.output or ARTIFACTS / f"agent-{args.mode}-{stamp}"
    output.mkdir(parents=True, exist_ok=True)
    if args.mode == "fixtures":
        from agent_demo import write_fixtures

        write_fixtures(output, args.seed, workflow=args.workflow)
        print(output / "cases.json")
        return 0
    with LocalVision(output / "model.log") as vision:
        if args.mode == "inspect":
            inspect(args, vision, output)
            return 0
        if args.mode == "evaluate":
            return int(not evaluate(args, vision, output)["passed"])
        from agent_demo import run_demo

        return run_demo(vision, output, args.workflow, args.benchmark, args.headless_benchmark)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError) as error:
        raise SystemExit(str(error)) from error
