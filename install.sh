#!/usr/bin/env bash
set -euo pipefail

repo=https://github.com/mintmy9527/model-audit.git

die() {
    printf '%s\n' "$*" >&2
    exit 1
}

init_skill() {
    local directory=$1
    cd -- "$directory"
    [[ -f SKILL.md && -f scripts/audit.py ]] || die "找不到完整的 model-audit Skill。"
    command -v python3 >/dev/null || die "请先安装 Python 3、venv 和 pip。"

    mkdir .model-audit-init.lock 2>/dev/null || die "无法取得初始化锁。请检查写入权限和其他正在运行的安装。"
    trap 'rmdir .model-audit-init.lock' EXIT
    if [[ ! -x .venv/bin/python ]]; then
        python3 -m venv .venv
    fi
    .venv/bin/python -m pip --disable-pip-version-check install --quiet 'tokenizers==0.22.2'
    .venv/bin/python scripts/audit.py setup
    .venv/bin/python scripts/audit.py demo
}

install_skill() (
    local action=$1
    local skills_dir=${CLAUDE_CONFIG_DIR:-"$HOME/.claude"}/skills
    local destination="$skills_dir/model-audit"

    command -v git >/dev/null || die "请先安装 Git。"
    mkdir -p -- "$skills_dir"
    local lock="$skills_dir/.model-audit-install.lock"
    mkdir -- "$lock" 2>/dev/null || die "无法取得安装锁。请检查写入权限和其他正在运行的安装。"
    trap 'rmdir -- "$lock"' EXIT

    if [[ -e "$destination" || -L "$destination" ]]; then
        if [[ -L "$destination" || ! -d "$destination/.git" ]] ||
            [[ $(git -C "$destination" config --local --get remote.origin.url) != "$repo" ]]; then
            die "目标已存在：$destination。请在现有目录运行其安装脚本的 init 命令，或备份该目录后再安装。"
        fi
        if [[ "$action" == update ]]; then
            [[ $(git -C "$destination" symbolic-ref --quiet --short HEAD) == main ]] ||
                die "请先切换到安装目录的 main 分支。"
            [[ -z $(git -C "$destination" status --porcelain) ]] ||
                die "安装目录有未提交的改动，请先处理再更新。"
            git -C "$destination" fetch --no-tags "$repo" refs/heads/main
            git -C "$destination" merge-base --is-ancestor HEAD FETCH_HEAD ||
                die "安装目录与公开版本存在分歧，已停止更新。"
            git -C "$destination" merge --ff-only FETCH_HEAD
        fi
    else
        [[ "$action" == install ]] || die "未找到安装，请先运行 install。"
        git clone --depth 1 --branch main -- "$repo" "$destination"
    fi

    (init_skill "$destination")
    printf 'model-audit 已就绪：%s\n' "$destination"
)

main() {
    [[ $# -le 1 ]] || die "用法：install.sh [install|update|init|--help]"
    case "${1:-install}" in
        install|update) install_skill "${1:-install}" ;;
        init)
            [[ -n ${BASH_SOURCE[0]:-} ]] || die "请在 Skill 目录运行 bash install.sh init。"
            init_skill "$(dirname -- "${BASH_SOURCE[0]}")"
            ;;
        -h|--help) printf '用法：install.sh [install|update|init|--help]\n' ;;
        *) die "用法：install.sh [install|update|init|--help]" ;;
    esac
}

main "$@"
