import json
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
MODEL = ROOT / 'ai' / 'tinyml' / 'model'
HEADER = ROOT / 'firmware' / 'uno-sensor' / 'include' / 'tinyml_model.h'


def export():
    metrics = json.loads((MODEL / 'metrics.json').read_text(encoding='utf-8'))
    data = (MODEL / 'model_int8.tflite').read_bytes()
    def floats(values):
        return ', '.join(f'{float(v):.9e}f' for v in values)
    chunks = [', '.join(f'0x{b:02x}' for b in data[i:i+12]) for i in range(0, len(data), 12)]
    content = (f"#pragma once\n// Model v1, {date.today().isoformat()}, dataset {metrics['dataset']}, int8 macro F1 {metrics['int8']['macro_f1']:.4f}.\n"
               '#define TINYML_MODEL_AVAILABLE 1\n#define TINYML_N_FEATURES 6\n#define TINYML_N_CLASSES 2\n#define TINYML_ARENA_SIZE (16 * 1024)\n\n'
               'alignas(16) const unsigned char g_tinyml_model[] = {\n  ' + ',\n  '.join(chunks) + '\n};\n'
               f'const unsigned int g_tinyml_model_len = {len(data)};\n'
               f"const float g_feature_mean[6] = {{{floats(metrics['mean'])}}};\n"
               f"const float g_feature_std[6] = {{{floats(metrics['std'])}}};\n")
    HEADER.write_text(content, encoding='utf-8')


if __name__ == '__main__':
    export()
