"""Conservative, source-language candidates for the Build 016 taxonomy."""

from __future__ import annotations

import re
import unicodedata


# These descriptors support discovery, not verified cause, harm or applicability.
CATEGORY_RULES = (
    ('IC01', 'Vehicles & Transportation', (
        ('Autonomous Vehicles', ('autonomous vehicle', 'self driving car', 'driverless car', 'robotaxi')),
        ('Driver Assistance Systems', ('driver assistance', 'autopilot', 'advanced driver assistance')),
        ('Railway Systems', ('railway system', 'train automation', 'autonomous train')),
        ('Aviation', ('aircraft', 'aviation', 'airplane', 'aircraft autopilot')),
        ('Logistics Automation', ('logistics automation', 'automated delivery', 'autonomous delivery')),
    )),
    ('IC02', 'Industrial Production', (
        ('Industrial Robotics', ('industrial robot', 'factory robot', 'robotic arm')),
        ('Manufacturing Automation', ('manufacturing automation', 'automated manufacturing', 'factory automation')),
        ('Machine Safety', ('machine safety', 'safety interlock', 'machine guarding')),
        ('Autonomous Production', ('autonomous production', 'automated production line')),
        ('Industrial Control Systems', ('industrial control system', 'industrial control', 'scada')),
        ('Production Interruptions', ('production shutdown', 'production interruption', 'factory shutdown')),
    )),
    ('IC03', 'Cybersecurity', (
        ('AI-Enabled Cyberattacks', ('ai enabled cyberattack', 'ai powered cyberattack', 'ai generated phishing')),
        ('Attacks Against AI Systems', ('attack against ai', 'attack on ai system', 'ai system breach', 'model theft')),
        ('Ransomware', ('ransomware',)),
        ('Data Breaches', ('data breach', 'data leak', 'data exfiltration')),
        ('Identity Compromise', ('identity theft', 'credential theft', 'stolen credentials', 'identity compromise')),
        ('Critical Infrastructure Attacks', ('critical infrastructure attack', 'power grid attack')),
        ('Software Exploitation', ('software exploitation', 'software exploit', 'exploited vulnerability')),
    )),
    ('IC04', 'Internet & Digital Platforms', (
        ('Social Media', ('social media', 'social network', 'facebook', 'instagram', 'tiktok')),
        ('Deepfakes', ('deepfake', 'deepfakes', 'synthetic media')),
        ('Online Fraud', ('online fraud', 'online scam', 'internet fraud')),
        ('Digital Privacy', ('digital privacy', 'online privacy', 'privacy violation')),
        ('Harmful Recommendations', ('harmful recommendation', 'harmful recommendations')),
        ('Online Consumer Protection', ('online consumer protection', 'online consumer harm')),
    )),
    ('IC05', 'AI Systems & Autonomous Agents', (
        ('Generative AI', ('generative ai', 'large language model', 'large language models', 'chatbot', 'chatbots', 'chatgpt', 'ai generated')),
        ('Autonomous Agents', ('autonomous agent', 'autonomous agents', 'ai agent', 'ai agents', 'agentic ai')),
        ('Incorrect Decisions', ('incorrect decision', 'automated decision', 'wrong decision')),
        ('Hallucinations', ('ai hallucination', 'hallucinated', 'hallucinations', 'fabricated citations')),
        ('Unauthorized Operations', ('unauthorized action', 'unauthorized operation', 'unauthorised action')),
        ('Uncontrolled Delegation', ('uncontrolled delegation', 'unauthorized delegation')),
    )),
    ('IC06', 'Business & Enterprise', (
        ('Enterprise Software', ('enterprise software', 'enterprise ai', 'business software')),
        ('Business Automation', ('business automation', 'business process automation')),
        ('Operational Decisions', ('operational decision', 'business decision')),
        ('Customer Service', ('customer service', 'customer support', 'customer chatbot')),
        ('Workforce Management', ('workforce management', 'employee monitoring', 'hiring algorithm')),
    )),
    ('IC07', 'Healthcare', (
        ('Medical Diagnostics', ('medical diagnosis', 'medical diagnostic', 'diagnostic algorithm')),
        ('Clinical Decision Support', ('clinical decision support', 'medical decision support')),
        ('Medical Devices', ('medical device', 'medical equipment', 'surgical robot')),
        ('Patient Safety', ('patient safety', 'patient harm', 'hospital patient')),
        ('Healthcare Data', ('healthcare data', 'medical records', 'patient data')),
    )),
    ('IC08', 'Finance & Banking', (
        ('Financial Fraud', ('financial fraud', 'bank fraud', 'investment scam')),
        ('Automated Trading', ('automated trading', 'algorithmic trading', 'trading algorithm')),
        ('Credit Decisions', ('credit decision', 'credit scoring', 'loan approval')),
        ('Payment Systems', ('payment system', 'payment processing', 'payment fraud')),
        ('Financial Data Protection', ('financial data breach', 'banking data', 'financial data protection')),
    )),
    ('IC09', 'Energy & Critical Infrastructure', (
        ('Electricity', ('electricity grid', 'power grid', 'electrical grid')),
        ('Water', ('water supply', 'water treatment', 'water utility')),
        ('Telecommunications', ('telecom network', 'telecommunications network', 'mobile network outage', 'telecom service', 'telco', 'telcos')),
        ('Energy Production', ('energy production', 'power plant', 'electricity generation')),
        ('Critical Infrastructure Automation', ('critical infrastructure automation', 'automated infrastructure control')),
    )),
    ('IC10', 'Education & Research', (
        ('Educational AI', ('educational ai', 'education ai', 'school ai', 'ai in education')),
        ('Research Integrity', ('research integrity', 'scientific paper', 'research paper', 'academic research')),
        ('Academic Assessment', ('academic assessment', 'student grading', 'automated grading', 'exam grading')),
        ('Student Protection', ('student safety', 'student privacy', 'student data')),
    )),
    ('IC11', 'Government & Public Institutions', (
        ('Public Administration', ('public administration', 'government agency', 'government department')),
        ('Automated Public Decisions', ('automated public decision', 'government algorithm', 'public benefit algorithm')),
        ('Justice Systems', ('court', 'judicial system', 'criminal justice', 'legal proceeding')),
        ('Public Services', ('public service', 'welfare benefits', 'government service')),
    )),
    ('IC12', 'Personal & Consumer Safety', (
        ('Personal Privacy', ('personal privacy', 'personal data', 'private information')),
        ('Child Protection', ('child safety', 'child protection', 'children', 'minor safety')),
        ('Consumer Harm', ('consumer harm', 'consumer safety', 'consumer protection')),
        ('AI Manipulation', ('ai manipulation', 'ai generated manipulation', 'manipulative chatbot')),
        ('Personal Digital Security', ('personal digital security', 'personal account compromise')),
    )),
    ('IC13', 'Environment & Agriculture', (
        ('Environmental Monitoring', ('environmental monitoring', 'environmental detection')),
        ('Agricultural Automation', ('agricultural automation', 'automated agriculture', 'precision agriculture')),
        ('Autonomous Agricultural Equipment', ('autonomous tractor', 'agricultural robot', 'autonomous farm equipment')),
        ('Environmental Harm', ('environmental harm', 'environmental damage', 'pollution incident')),
    )),
)


def _normalize(value: str) -> str:
    value = unicodedata.normalize('NFKD', value).encode('ascii', 'ignore').decode('ascii')
    return re.sub(r'[^a-z0-9]+', ' ', value.casefold()).strip()


_RULES = tuple(
    (category_id, category, tuple(
        (subcategory, tuple((term, re.compile(r'(?<!\w)' + re.escape(_normalize(term)) + r'(?!\w)'))
                            for term in terms))
        for subcategory, terms in subcategories
    ))
    for category_id, category, subcategories in CATEGORY_RULES
)

_CATEGORY_CONTEXT_RULES = {
    'IC13': tuple(re.compile(r'(?<!\w)' + re.escape(_normalize(term)) + r'(?!\w)')
                  for term in ('herbicide treatment', 'agricultural equipment', 'agricultural crops')),
}


def _present(pattern: re.Pattern, sentences: list[str]) -> bool:
    for sentence in sentences:
        for match in pattern.finditer(sentence):
            prefix = sentence[max(0, match.start() - 90):match.start()]
            if not re.search(r'\b(?:no|not|never|denied|without evidence of)\s+(?:\w+\s+){0,3}$', prefix):
                return True
    return False


def operational_category_candidates(record: dict) -> list[dict]:
    """Return traceable discovery candidates from reported title and summary only."""
    if not record.get('sources'):
        return []
    sentences = [_normalize(part) for field in ('title', 'summary')
                 for part in re.split(r'(?<=[.!?;])\s+|\n+', str(record.get(field) or ''))]
    candidates = []
    for category_id, category, subcategories in _RULES:
        matches = []
        for subcategory, rules in subcategories:
            for term, pattern in rules:
                if _present(pattern, sentences):
                    matches.append({'label': subcategory, 'sourceTerm': term})
                    break
        if matches or any(_present(pattern, sentences) for pattern in _CATEGORY_CONTEXT_RULES.get(category_id, ())):
            candidates.append({'id': category_id, 'label': category, 'subcategories': matches,
                               'status': 'CANDIDATE', 'basis': 'Source-language match; independent review required.'})
    return candidates
