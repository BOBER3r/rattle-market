#!/bin/bash
# ./prove.sh                 builds the casino, the market and the examples with their proofs. Exit 0 is the only pass.
# ./prove.sh run ARGS...     builds the demo, then runs it, for example: ./prove.sh run 60 45 10 yes
# ./prove.sh test            plants the bugs, and compares the casino, the market, the demo and the contracts with models
# ./prove.sh steal PATH      checks a submission to the challenge in challenge/README.md. Exit 0 means STOLEN.
# ./prove.sh steal-test [all] attacks the challenge's own rules
# ./prove.sh dev PKG [NAME]  lists the open goals in PKG, for example settle or market_demo. Not a verdict.
set -euo pipefail
here=$PWD
cd "$(dirname "$0")"
image=rattle-market:3237c14
docker image inspect "$image" > /dev/null 2>&1 || docker build --platform linux/amd64 -t "$image" .
in_box() {
  docker run --rm --init --platform linux/amd64 -v "$PWD":/work -v rattle-market-cache:/root/.cache -w /work "$image" "$@"
}
# A submission is a stranger's code. It gets no network, no rights and nothing of the host that it can write, and what
# it does write goes with its container. `timeout` is process 1, so nothing in there can stop it.
steal_box() {
  local mounts=() name
  for name in settle conserve challenge tests MODULE.bazel .bazelrc .bazelversion; do mounts+=(-v "$PWD/$name:/repo/$name:ro"); done
  # The first run builds our own market, which needs the network and an hour. Later runs start from that.
  docker run --rm --platform linux/amd64 -v rattle-steal-cache:/warm:ro "$image" test -f /warm/box.tar ||
    docker run --rm --init --platform linux/amd64 "${mounts[@]}" -v "${RATTLE_CACHE:-rattle-market-cache}":/root/.cache \
      -v rattle-steal-cache:/warm "$image" python3 -IB /repo/challenge/check.py prime
  docker run --rm --platform linux/amd64 --network none --cap-drop ALL --security-opt no-new-privileges \
    --user 10001:10001 --memory 8g --memory-swap 8g --cpus 4 --pids-limit 2000 --ulimit core=0 \
    --ulimit fsize=2147483648 -e HOME=/tmp -e USER=thief "${mounts[@]}" -v rattle-steal-cache:/warm:ro "$@"
}
case "${1:-}" in
  "")   in_box bazel build //conserve //settle //house //house_client //house_replay //market_demo //replay //examples/pool ;;
  run)  shift; in_box bazel run //market_demo -- "$@" ;;
  test) in_box python3 -Iu tests/run.py ;;
  steal)
    path=$(cd "$here" && cd "${2:?}" && pwd -P) || { echo "usage: ./prove.sh steal PATH, a folder with lib.rt, proofs/ and theft.txt" >&2; exit 2; }
    case "$path" in *[:,]*) echo "that path has a colon or a comma in it" >&2; exit 2 ;; esac
    steal_box -v "$path":/submission:ro "$image" timeout -k 10 1800 python3 -IB /repo/challenge/check.py judge || {
      code=$?
      [ $code = 124 ] || [ $code = 137 ] && echo "NO VERDICT. It ran out of time (30 minutes) or memory (8 GB)."
      exit $code
    } ;;
  steal-test)
    steal_box "$image" timeout -k 10 1800 python3 -IB /repo/challenge/tests/run.py ${2:+"$2"} ;;
  dev)  in_box bazel run "//$2:$2.dev" ${3:+-- --only "$3"} ;;
  *)    echo "unknown command: $1" >&2; exit 2 ;;
esac
