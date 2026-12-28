from __future__ import annotations

import dataclasses
import io
import math
import pathlib
import typing
import warnings

import pandas as pd
import typing_extensions as ty

from ngen.cal import _workdir as workdir
from ngen.cal import variable as mod_var


def record(
    score: Score,
    best_score: Score,
    model_variables: typing.Sequence[mod_var.VarValue],
    decision_variables: typing.Sequence[mod_var.VarValue],
    workdir: pathlib.Path | None = None,
) -> None:
    """record writes all log files for an iteration."""
    if workdir is None:
        workdir = pathlib.Path(".")
    write_best_params(workdir, BestScore.from_score(best_score, score.iteration))

    update_objective_log(workdir, score)

    mv_df = variables_dataframe(model_variables)
    update_model_variables_log(workdir, mv_df, score.iteration)

    dv_df = variables_dataframe(decision_variables)
    update_decision_variables_log(workdir, dv_df, score.iteration)


@dataclasses.dataclass(frozen=True, slots=True)
class Score:
    iteration: int
    score: float

    def best(self, other: Score, minmax: ty.Literal["min", "max"]) -> Score:
        if math.isnan(other.score):
            return self
        if math.isnan(self.score):
            return other
        pick = min if minmax == "min" else max
        return pick(self, other, key=lambda s: s.score)


@dataclasses.dataclass(frozen=True, slots=True)
class BestScore:
    current_iteration: int
    best_iteration: int
    best_iteration_score: float

    @classmethod
    def from_score(cls, score: Score, current_iteration: int) -> ty.Self:
        return cls(
            current_iteration=current_iteration,
            best_iteration=score.iteration,
            best_iteration_score=score.score,
        )


def _read_best_params(reader: io.TextIOBase) -> BestScore:
    current_iter = reader.readline()
    best_iter = reader.readline()
    best_iter_score = reader.readline()
    return BestScore(
        current_iteration=int(current_iter),
        best_iteration=int(best_iter),
        best_iteration_score=float(best_iter_score),
    )


def _read_objective_log(reader: io.TextIOWrapper) -> pd.DataFrame:
    return pd.read_csv(reader, header=None, names=["iteration", "value"])


def read_model_variables_log(path: pathlib.Path | workdir.WorkDirPool) -> pd.DataFrame:
    return pd.read_parquet(path_model_variables_log(path))


def read_decision_variables_log(
    path: pathlib.Path | workdir.WorkDirPool,
) -> pd.DataFrame:
    return pd.read_parquet(path_decision_variables_log(path))


def update_model_variables_log(
    path: pathlib.Path | workdir.WorkDirPool,
    new: pd.DataFrame,
    iteration: int,
) -> pd.DataFrame:
    path = path_model_variables_log(path)
    old = pd.read_parquet(path) if path.exists() else pd.DataFrame()
    df = _update_parameter_log(old, new, iteration)
    df.to_parquet(path)
    return df


def update_decision_variables_log(
    path: pathlib.Path | workdir.WorkDirPool,
    new: pd.DataFrame,
    iteration: int,
) -> pd.DataFrame:
    path = path_decision_variables_log(path)
    old = pd.read_parquet(path) if path.exists() else pd.DataFrame()
    df = _update_parameter_log(old, new, iteration)
    df.to_parquet(path)
    return df


class _ID_COLS_T(typing.NamedTuple):
    model: str
    param: str
    zone: str


# NOTE: must be a list; otherwise pandas will treat this as a multi-index
ID_COLS: typing.Final = list(_ID_COLS_T._fields)


def id_col_as_var_id(id_col: _ID_COLS_T | typing.Sequence[str]) -> mod_var.VarID:
    model, param, zone, *_ = id_col
    return mod_var.VarID.from_id_vars(model=model, name=param, zone=zone)


def _update_parameter_log(
    old: pd.DataFrame, new: pd.DataFrame, iteration: int
) -> pd.DataFrame:

    if new.empty:
        return old
    df = old if not old.empty else pd.DataFrame(columns=ID_COLS)
    # NOTE: this is a str _not_ an int
    col_name = str(iteration)
    new = new.rename(columns={"value": col_name})
    # SAFETY: in the case of restart, we may be trying to insert a column
    # that already exists. if that is the case, drop the previously
    # recorded column in favor of the new one. they should be equal,
    # but we cannot guarantee that. e.g. a non-deterministic derived
    # parameter.
    if col_name in df:
        if not (df[col_name] == new[col_name]).all():
            previous_values = df[[*ID_COLS, col_name]].to_string(index=False)
            new_values = new[[*ID_COLS, col_name]].to_string(index=False)
            warnings.warn(
                f"BMI parameter values for iteration {col_name} "
                f"in already exist and differ from the newly "
                f"computed values; overwriting the previously recorded "
                f"column. This can occur on restart. e.g. a non-deterministic "
                f"derived parameters. Ensure this behavior is intended.\n"
                f"Previous values:\n"
                f"{previous_values}\n"
                f"New values:\n"
                f"{new_values}",
                stacklevel=2,
            )
        df = df.drop(columns=[col_name])
    return df.merge(new, on=ID_COLS, how="outer")


def parameter_log_id_vars(df: pd.DataFrame) -> typing.Iterable:
    return (
        id_col_as_var_id(id_cols) for id_cols in df[ID_COLS].itertuples(index=False)
    )


def variables_dataframe(
    parameters: ty.Iterable[mod_var.VarValue],
) -> pd.DataFrame:
    rows = []
    for parameter in parameters:
        rows.append(
            {
                "model": parameter.model,
                "param": parameter.name,
                "zone": parameter.zone.as_str(),
                "value": parameter.value,
            }
        )
    return pd.DataFrame(rows)


def _pool_base_or_path(path: pathlib.Path | workdir.WorkDirPool) -> pathlib.Path:
    if isinstance(path, workdir.WorkDirPool):
        return path.base_dir
    return path


def path_model_variables_log(dir: pathlib.Path | workdir.WorkDirPool) -> pathlib.Path:
    return _pool_base_or_path(dir) / "ngen_cal_bmi_parameter_df_state.parquet"


def path_decision_variables_log(
    dir: pathlib.Path | workdir.WorkDirPool,
) -> pathlib.Path:
    return _pool_base_or_path(dir) / "ngen_cal_parameter_df_state.parquet"


def path_objective_log(dir: pathlib.Path | workdir.WorkDirPool) -> pathlib.Path:
    return _pool_base_or_path(dir) / "objective_log.txt"


def path_best_params(dir: pathlib.Path | workdir.WorkDirPool) -> pathlib.Path:
    return _pool_base_or_path(dir) / "best_params.txt"


def update_objective_log(
    workdir: pathlib.Path | workdir.WorkDirPool,
    score: Score,
) -> None:
    with open(path_objective_log(workdir), "a+") as fp:
        _update_objective_log(fp, score.iteration, score.score)


def _update_objective_log(writer: io.TextIOBase, iteration: int, score: float) -> None:
    writer.write(f"{iteration}, {score}\n")


def write_best_params(
    workdir: pathlib.Path | workdir.WorkDirPool, score: BestScore
) -> None:
    with open(path_best_params(workdir), "w+") as fp:
        _write_best_params(fp, score)


def _write_best_params(writer: io.TextIOBase, score: BestScore) -> None:
    writer.write(
        f"{score.current_iteration}\n"
        f"{score.best_iteration}\n"
        f"{score.best_iteration_score}\n"
    )


def path_ngen_log(workdir: pathlib.Path) -> pathlib.Path:
    return workdir / "ngen.log"


def iteration_decision_variables(
    decision_variables: pd.DataFrame,
    iteration: int,
) -> list[mod_var.VarValue]:
    id_cols = [*ID_COLS, str(iteration)]
    return [
        id_col_as_var_id(var_id).with_value(value)
        for *var_id, value in decision_variables[id_cols].itertuples(
            index=False,
        )
    ]
