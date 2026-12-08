# Factory plugin

Six supervisor skills delegate work to the Python controller and native coding tools. They do not implement a competing agent loop.

Install the runtime from the full source checkout (`python3 -m pip install -e .`), then load this directory with `claude --plugin-dir /path/to/ai-product-factory/plugins/factory`. For an editable checkout without installation, set `FACTORY_HOME=/path/to/ai-product-factory`. Use `FACTORY_PYTHON` if the runtime lives in a virtual environment.

Available commands: `/factory:init`, `/factory:add`, `/factory:board`, `/factory:run`, `/factory:approve`, `/factory:reject`. Work-repository configuration and evidence stay in the runtime's ignored state directory. No target-repository plugin settings are installed automatically.

Marketplace installation: `/plugin install factory --marketplace Chandramani/ai-product-factory`. Install the Python runtime separately as described above.
