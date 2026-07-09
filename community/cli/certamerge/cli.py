from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Optional

import typer
import yaml

from .car import write_json
from .gate import gate_repo
from .recover import recover_repo
from .verifier import explain_car as explain_car_text
from .verifier import load_car
from .verifier import verify_car as verify_car_file

app = typer.Typer(no_args_is_help=True, add_completion=False)


def emit_json_payload(payload: dict, json_output: bool, json_output_path: Optional[Path]) -> bool:
    if json_output_path:
        write_json(json_output_path, payload)
    if json_output:
        typer.echo(json.dumps(payload, indent=2))
        return True
    return False


@app.command()
def verify_car(path: Path) -> None:
    result = verify_car_file(path)
    typer.echo(json.dumps(result, indent=2))
    if not result["valid"]:
        raise typer.Exit(code=1)


@app.command()
def explain_car(
    path: Path,
    json_output: Annotated[bool, typer.Option("--json", help="Emit machine-readable JSON.")] = False,
    json_output_path: Annotated[
        Optional[Path],
        typer.Option("--json-output", help="Write machine-readable JSON to a UTF-8 file."),
    ] = None,
) -> None:
    try:
        if json_output or json_output_path:
            car = load_car(path)
            verification = verify_car_file(path)
            if not verification["valid"]:
                raise ValueError("CAR verification failed: " + "; ".join(verification["errors"]))
            payload = {
                "car_id": car.get("car_id", ""),
                "verdict": car.get("verdict", {}).get("state", ""),
                "policy_reason": car.get("verdict", {}).get("policy_reason", ""),
                "missing_proof": car.get("missing_proof", []),
                "repair_missions": car.get("repair_missions", []),
                "accountable_next_action": car.get("accountable_next_action", {}),
                "record_state": car.get("record_state", ""),
                "change": car.get("change", {}),
                "policy": car.get("policy", {}),
                "verification": verification,
            }
            if emit_json_payload(payload, json_output, json_output_path):
                return
        verification = verify_car_file(path)
        if not verification["valid"]:
            raise ValueError("CAR verification failed: " + "; ".join(verification["errors"]))
        typer.echo(explain_car_text(path))
    except ValueError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc


@app.command()
def recover(
    repo: Path,
    output: Optional[Path] = None,
    suggest_policy: bool = False,
    json_output: Annotated[bool, typer.Option("--json", help="Emit machine-readable JSON.")] = False,
    json_output_path: Annotated[
        Optional[Path],
        typer.Option("--json-output", help="Write machine-readable JSON to a UTF-8 file."),
    ] = None,
) -> None:
    try:
        snapshot = recover_repo(repo)
    except ValueError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    if output:
        write_json(output, snapshot)
    if emit_json_payload(snapshot, json_output, json_output_path):
        return
    profile = snapshot["profile"]
    typer.echo(f"Verdict: {snapshot['verdict']}")
    typer.echo("Policy reason: Recover checks repo-adaptive proof signals without claiming security correctness.")
    typer.echo(f"Repo profile: {profile['type']}")
    typer.echo("Ecosystems: " + ", ".join(profile["ecosystems"]))
    if snapshot["missing_proof"]:
        typer.echo("Missing proof: " + ", ".join(item["type"] for item in snapshot["missing_proof"]))
    else:
        typer.echo("Missing proof: No missing proof required by current policy.")
    action = "Review generated repair missions and rerun CertaMerge after evidence is present."
    typer.echo(f"Accountable next action: repo-owner - {action}")
    if suggest_policy:
        typer.echo("Suggested policy:")
        typer.echo(yaml.safe_dump(snapshot["suggested_policy"], sort_keys=False).rstrip())
    if output:
        typer.echo(f"Repo Proof Snapshot: {output}")


@app.command("suggest-policy")
def suggest_policy(repo: Path, output: Optional[Path] = None) -> None:
    try:
        snapshot = recover_repo(repo)
    except ValueError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    policy = snapshot["suggested_policy"]
    rendered = yaml.safe_dump(policy, sort_keys=False)
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered, encoding="utf-8")
        typer.echo(f"Suggested policy: {output}")
    else:
        typer.echo(rendered.rstrip())


@app.command()
def gate(
    repo: Annotated[Path, typer.Option("--repo")],
    policy: Annotated[Path, typer.Option("--policy")],
    output: Optional[Path] = None,
    changed_files: Annotated[Optional[Path], typer.Option("--changed-files")] = None,
    base: Annotated[Optional[str], typer.Option("--base")] = None,
    head: Annotated[Optional[str], typer.Option("--head")] = None,
    json_output: Annotated[bool, typer.Option("--json", help="Emit machine-readable JSON.")] = False,
    json_output_path: Annotated[
        Optional[Path],
        typer.Option("--json-output", help="Write machine-readable JSON to a UTF-8 file."),
    ] = None,
) -> None:
    try:
        result = gate_repo(repo, policy, output, changed_files_path=changed_files, base=base, head=head)
    except ValueError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    if emit_json_payload(result, json_output, json_output_path):
        return
    typer.echo(f"Verdict: {result['verdict']}")
    typer.echo(f"Policy reason: {result['policy_reason']}")
    if result["missing_proof"]:
        typer.echo("Missing proof: " + ", ".join(item["type"] for item in result["missing_proof"]))
    else:
        typer.echo("Missing proof: No missing proof required by current policy.")
    next_action = result["accountable_next_action"]
    typer.echo(f"Accountable next action: {next_action['owner']} - {next_action['action']}")
    typer.echo(f"CAR: {result['car_path'] if result['car_path'] else 'not written; pass --output to persist'}")
