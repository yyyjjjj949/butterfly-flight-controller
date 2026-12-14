# Load the roll add-on before the frozen flight entry point starts.
try:
    import json
    import bfly_roll
    with open('/bfly_config.json', 'r') as _bfly_file:
        _bfly_cfg = json.load(_bfly_file)
    bfly_roll.install_hook(_bfly_cfg)
    del _bfly_cfg, _bfly_file
except Exception as _bfly_error:
    print('BFLY ORIGINAL', _bfly_error)
