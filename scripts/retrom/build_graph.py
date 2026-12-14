"""Partition MAME device and format objects by true symbol reachability."""
from collections import Counter
from pathlib import Path
import shlex
import subprocess

SHARED_FAMILY_THRESHOLD = 6


def make_values(project, name, env):
    variables = ("OBJECTS", "TARGET", "ALL_CXXFLAGS", "FORCE_INCLUDE", "LIBDEPS")
    recipe = "retrom-values:;@" + "".join(f"$(info RETROM_{key}=$({key}))" for key in variables) + ":"
    result = subprocess.run(["make", "--no-print-directory", "-s", "-f", name + ".make",
                             "config=libretro", "--eval=" + recipe, "retrom-values"],
                            cwd=project, env=env, check=True, text=True, capture_output=True)
    values = dict(line.removeprefix("RETROM_").split("=", 1)
                  for line in result.stdout.splitlines() if line.startswith("RETROM_"))
    for key in ("OBJECTS", "LIBDEPS"):
        values[key] = [(project / path).resolve() for path in shlex.split(values[key])]
    values["TARGET"] = (project / values["TARGET"]).resolve()
    values["FLAGS"] = shlex.split(values["ALL_CXXFLAGS"] + " " + values["FORCE_INCLUDE"])
    return values


def typed_symbols(objects, env):
    """Return (strong_defs, weak_defs, undefined) from llvm-nm across .o/.a paths."""
    if not objects:
        return {}, {}, {}
    llvm = Path(env["EMSCRIPTEN"]).parent / "bin" / "llvm-nm"
    result = subprocess.run([str(llvm), "-P", "-A", "--extern-only", *sorted(map(str, objects))],
                            env=env, text=True, capture_output=True, check=True)
    strong, weak, undefined = {}, {}, {}
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) < 3:
            continue
        path, symbol, kind = fields[0].removesuffix(":"), fields[1], fields[2]
        if kind in ("U", "w", "v"):
            undefined.setdefault(path, set()).add(symbol)
        elif kind in ("W", "V"):
            weak.setdefault(symbol, set()).add(path)
        else:
            strong.setdefault(symbol, set()).add(path)
    return strong, weak, undefined


def symbols(objects, env):
    strong, weak, undefined = typed_symbols(objects, env)
    definitions = {sym: set(paths) for sym, paths in strong.items()}
    for sym, paths in weak.items():
        definitions.setdefault(sym, set()).update(paths)
    return definitions, undefined


def reachable_objects(seed_undefs, local_defs, core_defs, strong_defs, weak_defs, pool_undefs, preferred=()):
    """Compute the exact transitively reachable object closure from seed undefined symbols.

    Prefers strong definitions over weak template instantiations and skips symbols
    already satisfied by core libraries or the family's own driver objects.
    """
    preferred_set = set(preferred)
    visited = set()
    queue = []

    def resolve(sym):
        if sym in core_defs or sym in local_defs:
            return ()
        if sym in strong_defs:
            return strong_defs[sym]
        if sym in weak_defs:
            candidates = weak_defs[sym]
            if candidates.intersection(visited):
                return ()
            pref = candidates.intersection(preferred_set)
            return (min(pref),) if pref else (min(candidates),)
        return ()

    for sym in sorted(seed_undefs):
        for obj in sorted(resolve(sym)):
            if obj not in visited:
                visited.add(obj)
                queue.append(obj)
    while queue:
        obj = queue.pop(0)
        for sym in sorted(pool_undefs.get(obj, ())):
            for dep in sorted(resolve(sym)):
                if dep not in visited:
                    visited.add(dep)
                    queue.append(dep)
    return visited


def select_partition(family_reachable, strong_defs, weak_defs, pool_undefs, core_defs,
                     core_required=(), excluded_from_common=(), min_shared_families=SHARED_FAMILY_THRESHOLD):
    """Split reachable device/format objects into closed common vs per-family sets."""
    excluded = set(excluded_from_common)
    required = set(core_required)
    occurrences = Counter(obj for objs in family_reachable.values() for obj in objs)
    candidates = {obj for obj, count in occurrences.items()
                  if count >= min_shared_families and obj not in excluded} | required

    # Effective non-core definitions for closure verification: prefer strong definers.
    eff_defs = {sym: set(paths) for sym, paths in strong_defs.items() if sym not in core_defs}
    for sym, paths in weak_defs.items():
        if sym not in core_defs and sym not in eff_defs:
            eff_defs[sym] = set(paths)

    common = closed_common(candidates, eff_defs, pool_undefs)
    if not required.issubset(common):
        raise RuntimeError(f"Core-required device objects excluded from common: {sorted(required - common)}")
    specific = {name: sorted(objs - common) for name, objs in family_reachable.items()}
    return sorted(common), specific


def partition(project, projects, env, core_inputs=(), supplemental=(), min_shared_families=None):
    optional_objects = {str(p) for p in make_values(project, "optional", env)["OBJECTS"]}
    format_objects = {str(p) for p in make_values(project, "formats", env)["OBJECTS"]}
    supplemental_objects = {str(Path(p).resolve()) for p in supplemental}
    all_objects = optional_objects | format_objects | supplemental_objects

    genie_hints = {}
    driver_by_family = {}
    for name, directory in projects.items():
        hints = [p for library in ("optional", "formats")
                 for p in make_values(directory, library, env)["OBJECTS"]]
        genie_hints[name] = {str(path).replace("mame_poc_" + name, "mame_poc_all") for path in hints}
        drvs = make_values(directory, "mame_poc_" + name, env)["OBJECTS"]
        driver_by_family[name] = [str(p).replace("mame_poc_" + name, "mame_poc_all") for p in drvs]

    all_drivers = sorted({d for drvs in driver_by_family.values() for d in drvs})
    pool_strong, pool_weak, pool_undef = typed_symbols(all_objects, env)
    drv_strong, drv_weak, drv_undef = typed_symbols(all_drivers, env)
    core_strong, core_weak, core_undef = typed_symbols(core_inputs, env)
    core_defs = set(core_strong) | set(core_weak)

    core_seed = {sym for syms in core_undef.values() for sym in syms}
    core_required = reachable_objects(
        core_seed, set(), core_defs, pool_strong, pool_weak, pool_undef,
    )

    family_reachable = {}
    for name, drvs in driver_by_family.items():
        drv_set = set(drvs)
        local_defs = (
            {sym for sym, paths in drv_strong.items() if paths & drv_set}
            | {sym for sym, paths in drv_weak.items() if paths & drv_set}
        )
        seeds = {sym for d in drvs for sym in drv_undef.get(d, ())}
        family_reachable[name] = reachable_objects(
            seeds, local_defs, core_defs, pool_strong, pool_weak, pool_undef,
            preferred=genie_hints[name],
        )

    if min_shared_families is None:
        min_shared_families = SHARED_FAMILY_THRESHOLD if len(projects) >= SHARED_FAMILY_THRESHOLD * 2 else 2

    common, specific = select_partition(
        family_reachable,
        pool_strong,
        pool_weak,
        pool_undef,
        core_defs,
        core_required=core_required,
        excluded_from_common=format_objects - core_required,
        min_shared_families=min_shared_families,
    )
    reachable_union = {obj for objs in family_reachable.values() for obj in objs} | core_required
    pruned = len(all_objects - reachable_union)
    print(
        f"Closed shared device graph (k>={min_shared_families}, formats private): "
        f"{len(common)} common of {len(reachable_union)} reachable ({pruned} unreachable pruned)",
        flush=True,
    )
    return common, specific


def closed_common(candidates, definitions, undefined):
    common = set(candidates)
    while True:
        remove = {path for path in common if any(
            symbol in definitions and not definitions[symbol].intersection(common)
            for symbol in undefined.get(path, set()))}
        if not remove:
            return common
        common -= remove


def archive(path, objects, env):
    # Replace only the generated archive, so removed objects cannot remain members.
    path.unlink(missing_ok=True)
    if objects:
        subprocess.run([str(Path(env["EMSCRIPTEN"]) / "emar"), "rcs", str(path), *map(str, objects)],
                       env=env, check=True)
        return [path]
    return []
