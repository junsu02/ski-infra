"""CRD(YAML)에서 kubeconform이 읽는 JSON 스키마를 뽑는다. scripts/k8s-check.sh가 쓴다.

공개 CRD 카탈로그는 차트보다 늦게 갱신되어 새 필드를 틀렸다고 한다(CloudNativePG 1.31의 DatabaseRole.password 등).
그래서 우리가 고정한 차트 버전의 CRD에서 직접 스키마를 만든다.
  python crd2schema.py <출력 폴더> <렌더링한 YAML>...
출력: <출력 폴더>/<group>/<kind 소문자>_<version>.json
kubeconform -strict와 같은 뜻이 되도록, 알려지지 않은 필드를 허용한다고 적지 않은 객체에는
additionalProperties: false를 붙인다(kubeconform의 openapi2jsonschema.py와 같은 방식).
"""
import json
import os
import sys

import yaml


class Loader(yaml.SafeLoader):
    """CRD 설명문의 '=' 한 글자가 YAML 1.1의 value 태그로 읽혀 safe_load가 멈추는 것을 막는다(kube-prometheus-stack CRD)."""


Loader.add_constructor("tag:yaml.org,2002:value", lambda loader, node: loader.construct_scalar(node))


def strict(node):
    if isinstance(node, dict):
        if (node.get('type') == 'object' and 'properties' in node
                and 'additionalProperties' not in node
                and not node.get('x-kubernetes-preserve-unknown-fields')):
            node['additionalProperties'] = False
        for v in node.values():
            strict(v)
    elif isinstance(node, list):
        for v in node:
            strict(v)
    return node


def main() -> None:
    out, files = sys.argv[1], sys.argv[2:]
    n = 0
    for path in files:
        with open(path, encoding='utf-8') as f:
            for doc in yaml.load_all(f, Loader=Loader):
                if not doc or doc.get('kind') != 'CustomResourceDefinition':
                    continue
                spec = doc['spec']
                kind = spec['names']['kind'].lower()
                for v in spec['versions']:
                    schema = strict(v['schema']['openAPIV3Schema'])
                    d = os.path.join(out, spec['group'])
                    os.makedirs(d, exist_ok=True)
                    with open(os.path.join(d, f"{kind}_{v['name']}.json"), 'w', encoding='utf-8') as f2:
                        json.dump(schema, f2)
                    n += 1
    print(f'CRD 스키마 {n}개')


if __name__ == '__main__':
    main()
