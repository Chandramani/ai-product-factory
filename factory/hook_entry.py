"""Absolute-path native hook entry point; no dependency on the target's Python path."""
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from factory.hooks import native_hook

if __name__ == '__main__':
    try:
        event = json.load(sys.stdin)
        if len(sys.argv) > 1:
            config = Path(sys.argv[1])
        else:
            cwd = Path(event.get('cwd', Path.cwd())).resolve()
            config = next((p / '.factory-hooks.json' for p in [cwd, *cwd.parents] if (p / '.factory-hooks.json').exists()), None)
            if config is None:
                raise ValueError('No controller-owned hook configuration found')
        raise SystemExit(native_hook(config, event))
    except (OSError, ValueError, KeyError) as exc:
        print(f'Factory hook failed: {exc}', file=sys.stderr)
        raise SystemExit(2)
