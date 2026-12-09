"""구성도 세 장을 코드로 그린다(C4 모델: 시스템 맥락 → 컨테이너 → 배포).

    python docs/architecture/draw.py   # 이 폴더에 1-context.png, 2-container.png, 3-deployment.png

- 필요한 것: Graphviz(`brew install graphviz`), `pip install -r docs/architecture/requirements.txt`
- 1·2번은 C4 표기(사람·시스템·컨테이너 상자, 상자마다 [종류: 기술]과 하는 일, 화살표마다 무엇을·어떻게)를 따른다.
  diagrams.c4 모듈은 설명을 영문 폭으로 줄바꿈해서 한글이 넘치므로 같은 모양을 여기서 만든다.
- 3번은 쿠버네티스·오픈소스 아이콘으로 실제로 어디에 무엇이 놓이는지 그린다.
- 아직 코드에 없는 것은 점선으로 그린다(Valkey).
"""
from __future__ import annotations

import html
import os

from diagrams import Cluster, Diagram, Edge, Node
from diagrams.generic.network import Firewall
from diagrams.generic.storage import Storage
from diagrams.k8s.clusterconfig import HPA
from diagrams.k8s.compute import STS, Deploy, Pod
from diagrams.k8s.network import Ing
from diagrams.onprem.ci import GithubActions
from diagrams.onprem.client import User, Users
from diagrams.onprem.container import Docker
from diagrams.onprem.database import Postgresql
from diagrams.onprem.monitoring import Prometheus
from diagrams.onprem.network import Internet

FONT = 'Apple SD Gothic Neo'
# C4 모델의 기본 색
PERSON, SYSTEM, CONTAINER, EXTERNAL = '#08427B', '#1168BD', '#438DD5', '#8C8C8C'
GRAY = '#707070'

# 기본값 ortho(직각 선)는 화살표 설명을 선에서 떨어뜨려 놓아서 곡선으로 바꾼다
GRAPH = dict(fontname=FONT, fontsize='20', labelloc='t', pad='0.5', nodesep='0.8', ranksep='1.0', dpi='150',
             splines='spline')
NODE = dict(fontname=FONT, fontsize='12')
EDGE = dict(fontname=FONT, fontsize='11', color=GRAY, fontcolor='#404040')


def _label(name: str, kind: str, desc: str = '') -> str:
    rows = [f'<font point-size="15"><b>{html.escape(name)}</b></font>',
            f'<font point-size="10">[{html.escape(kind)}]</font>']
    if desc:
        rows.append('')
        rows += [f'<font point-size="11">{html.escape(line)}</font>' for line in desc.split('\n')]
    return '<' + '<br/>'.join(rows) + '>'


def box(name, kind, desc='', color=CONTAINER, shape='rect', planned=False, **kw):
    """C4 상자. planned=True면 아직 코드에 없어서 점선·흐린 색으로 그린다."""
    style = 'filled,rounded' if shape == 'rect' else 'filled'
    attrs = dict(label=_label(name, kind, desc), shape=shape, style=style + (',dashed' if planned else ''),
                 fillcolor='#9DBFE3' if planned else color, color='#2F5F8F' if planned else color,
                 fontcolor='white', penwidth='1.5' if planned else '1', margin='0.25,0.15', labelloc='c',
                 width='2.6', height='1.3')
    attrs.update(kw)
    return Node(**attrs)


def person(name, desc, **kw):
    return box(name, '사람', desc, color=PERSON, **kw)


def rel(what: str, how: str = '', planned=False, **kw) -> Edge:
    """C4 관계: 무엇을 하는지와 [어떻게]를 적는다. 화살표는 요청을 시작하는 쪽에서 나간다."""
    rows = [html.escape(line) for line in what.split('\n')]
    if how:
        rows.append(f'<font point-size="9">[{html.escape(how)}]</font>')
    attrs = dict(label='<' + '<br/>'.join(rows) + '>', style='dashed' if planned else 'solid')
    attrs.update(kw)
    return Edge(**attrs)


def group(name: str, **kw) -> Cluster:
    attrs = dict(fontname=FONT, fontsize='14', labeljust='l', margin='20')
    attrs.update(kw)
    return Cluster(name, graph_attr=attrs)


def legend(*items: tuple[str, str, bool]) -> Node:
    """범례: (색, 설명, 점선 여부)"""
    cells = ''.join(
        f'<tr><td width="28" height="16" bgcolor="{c}" {"style=\"dashed\" " if dashed else ""}border="1" color="{c}"></td>'
        f'<td align="left"><font point-size="11">  {html.escape(text)}</font></td></tr>'
        for c, text, dashed in items)
    return Node(label=f'<<table border="0" cellspacing="4" cellpadding="2">{cells}</table>>', shape='plaintext')


def context():
    with Diagram('1. 시스템 맥락 — 누가 쓰고 무엇에 기대나', filename='1-context', show=False, direction='TB',
                 outformat='png', graph_attr=GRAPH, node_attr=NODE, edge_attr=EDGE):
        skier = person('스키어', '레벨2 검정을 준비하는\n성인 스키어')
        admin = person('운영자', '배포·관측·장애 대응\n(과제 수행자)')
        svc = box('스키 모의검정 리포트 서비스', '소프트웨어 시스템',
                  '스키 영상에서 턴 리듬·몸 기울기를 재서\n참고 점수, 장면별 감점, 결과 영상을 준다',
                  color=SYSTEM, width='4.2', height='1.6')
        llm = box('학교 SOLID LLM', '외부 시스템', '코치 한마디 문장을 만든다', color=EXTERNAL)
        gh = box('GitHub', '외부 시스템', '코드, CI(Actions),\n컨테이너 이미지(GHCR)', color=EXTERNAL)
        cloud = box('Solid Cloud', '외부 시스템 · CloudStack', '학교 클라우드:\nVM·네트워크·로드밸런서', color=EXTERNAL)

        skier >> rel('영상을 올리고\n진행·리포트를 본다', 'HTTPS') >> svc
        admin >> rel('배포하고 지표를 본다', 'VPN · kubectl · Grafana') >> svc
        admin >> rel('코드를 올린다', 'git') >> gh
        admin >> rel('네트워크·VM을 만든다', 'Terraform') >> cloud
        svc >> rel('점수·감점 요약을 보내\n코치 문장을 받는다', 'HTTPS · 숫자만') >> llm
        svc >> rel('이미지를 받는다', 'HTTPS') >> gh
        svc >> rel('VM 위에서 돈다', style='dotted') >> cloud

        legend((PERSON, '사람', False), (SYSTEM, '만드는 시스템', False), (EXTERNAL, '외부 시스템', False))


def container():
    with Diagram('2. 컨테이너 — 서비스 안에서 따로 도는 것들', filename='2-container', show=False, direction='TB',
                 outformat='png', graph_attr=GRAPH, node_attr=NODE, edge_attr=EDGE):
        # ordering=out: 스키어에서 나가는 선의 순서대로(web, api, worker) 왼쪽부터 놓는다
        skier = person('스키어', '브라우저로 쓴다', ordering='out')
        with group('스키 모의검정 리포트 서비스  (한 주소에서 경로로 나눈다: / → web, /api → api, /ski → 저장소)',
                   style='dashed', color=GRAY, bgcolor='white', labelloc='b'):  # 제목을 아래에(위는 선이 지난다)
            web = box('web', '컨테이너: nginx', '화면(HTML·JS)을 준다')
            api = box('api', '컨테이너: Spring Boot (Java)', '작업 접수, 업로드 URL 발급,\n진행·리포트 조회', width='3.0')
            worker = box('worker', '컨테이너: Python', '포즈 추정 → 분석 → 점수\n→ 결과 영상 → 코치 한마디', width='3.0',
                         ordering='out')  # 학교 LLM을 저장소 오른쪽에
            db = box('PostgreSQL', '데이터베이스: CloudNativePG', '작업 테이블 = 대기열,\n분석 결과 재사용 기록',
                     shape='cylinder', width='3.0', height='1.5')
            s3 = box('객체 저장소', '데이터베이스: SeaweedFS (S3 호환)', '원본·결과 영상, 리포트,\n포즈 중간 결과(pose.npz)',
                     shape='cylinder', width='3.2', height='1.5')
            cache = box('Valkey', '캐시 · 아직 코드에 없음', '진행·리포트 조회 캐시', shape='cylinder', planned=True,
                        height='1.5')
        llm = box('학교 SOLID LLM', '외부 시스템', '코치 한마디 문장', color=EXTERNAL)

        skier >> rel('화면을 연다', 'HTTPS · /') >> web
        skier >> rel('작업 등록,\n진행·리포트 조회', 'HTTPS · /api') >> api
        skier >> Edge(style='invis') >> worker  # 배치용(worker를 api 오른쪽에)
        skier >> rel('영상 올리기·결과 받기', 'HTTPS · /ski · 만료 URL') >> s3
        api >> rel('작업 등록·조회', 'SQL') >> db
        api >> rel('URL 서명, 결과 확인', 'S3 API') >> s3
        api >> rel('조회 캐시', 'RESP', planned=True) >> cache
        worker >> rel('대기 작업 가져가기,\n상태 갱신', 'SQL · SKIP LOCKED') >> db
        worker >> rel('영상 받기, 결과 올리기', 'S3 API') >> s3
        worker >> rel('점수 요약 → 코치 문장', 'HTTPS · 숫자만') >> llm

        key = legend((PERSON, '사람', False), (CONTAINER, '컨테이너(도커 이미지)', False),
                     ('#9DBFE3', '계획(아직 코드에 없음)', True), (EXTERNAL, '외부 시스템', False))
        key >> Edge(style='invis') >> llm  # 배치용(학교 LLM을 오른쪽 범례 아래로)


def deployment():
    k3s = 'k3s 클러스터 (쿠버네티스)'
    with Diagram('3. 배포 — Solid Cloud 위 k3s', filename='3-deployment', show=False, direction='TB',
                 outformat='png', graph_attr=GRAPH | dict(nodesep='0.5', ranksep='0.8', compound='true'),
                 node_attr=NODE, edge_attr=EDGE):
        skier = Users('스키어')
        admin = User('운영자\nOpenVPN · kubectl · Terraform')
        ci = GithubActions('GitHub Actions\n테스트 → 도커 빌드 → trivy')
        ghcr = Docker('GHCR\n도커 이미지 3개 (amd64)')

        with group('Solid Cloud 격리 네트워크  ·  전부 Terraform으로 만든다', bgcolor='#F4F6F8', labeljust='r'):
            vr = Firewall('가상 라우터: 방화벽 · 로드밸런서\n들어옴 443만, 관리 포트는 VPN 대역만')
            with group(k3s, bgcolor='#E8F0FA'):
                with group('앱 노드 ×3  ·  k3s 서버(etcd) 겸용  ·  1대가 죽어도 버팀', bgcolor='#FFFFFF', labeljust='r'):
                    with group('입구', style='dashed', color=GRAY, fontsize='12', bgcolor='white'):
                        ing = Ing('ingress (Traefik)\nTLS · 경로 분배 · 요청 수 제한')
                        web = Pod('web ×3')
                        api = Deploy('api ×2~N\nHPA(CPU)')
                    with group('데이터', style='dashed', color=GRAY, fontsize='12', bgcolor='white'):
                        db = Postgresql('PostgreSQL 주·복제\nCloudNativePG · 작업 대기열')
                        s3 = Storage('SeaweedFS\n영상 2벌 복제')
                        cache = STS('Valkey (계획)\n조회 캐시')  # Valkey 아이콘이 없어 StatefulSet으로 그린다
                    with group('운영', style='dashed', color=GRAY, fontsize='12', bgcolor='white'):
                        mon = Prometheus('Prometheus · Grafana\n지표 · 알림')
                        keda = HPA('KEDA\n대기 작업 수로 조절')
                with group('워커 노드 ×2~N  ·  워커 전용(taint)\n나가는 길 제한(NetworkPolicy)', bgcolor='#FFF6EE'):
                    worker = Pod('worker ×0~N\n포즈 · 점수 · 결과 영상')
        llm = Internet('학교 SOLID LLM')

        skier >> Edge(label='HTTPS 443') >> vr
        admin >> Edge(label='SSH · kubectl\n(VPN 대역만)', style='dashed') >> vr
        ci >> Edge(label='push') >> ghcr
        ghcr >> Edge(label='이미지 pull', lhead='cluster_' + k3s) >> ing
        vr >> ing
        ing >> Edge(label='/') >> web
        ing >> Edge(label='/api') >> api
        ing >> Edge(label='/ski 만료 URL') >> s3
        api >> db
        api >> s3
        api >> Edge(style='dashed') >> cache
        keda >> Edge(label='대기 수 조회', style='dashed') >> db
        keda >> Edge(label='0 ↔ N', color='#D35400', fontcolor='#D35400') >> worker
        worker >> Edge(label='작업 가져가기') >> db
        worker >> Edge(label='영상·결과') >> s3
        worker >> Edge(label='HTTPS\n(허용된 나가는 길)') >> llm


if __name__ == '__main__':
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    context()
    container()
    deployment()
