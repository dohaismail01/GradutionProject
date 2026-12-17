"""Case 1 blueprint: "Chest pain at 3 a.m." (Mr. Adel, 58).

Authored from `data/case/Case1_raw_case.pdf` and the faculty lectures (IHD, Aorta, Arrhythmia,
Valvular 1, Heart failure, Pericardial). Every option cites its lecture in `anchor`.
Options with `needs_review=True` are NOT directly covered by a lecture and must be confirmed
by Dr. Mohamed before release (see README "Items for clinical review").

Levels
  easy   : PCI-capable hospital, standard (inferior STEMI)
  medium : district hospital, cath lab 3 h away; variant B2 = hidden stroke 4 months ago
  hard   : dissection version (type A aortic dissection behind the same ECG)
"""
from __future__ import annotations

from .models import CaseSpec, Effects, Justification, Option, Outcome, Route, Stage, Text

STD = {"variant": "standard"}
HARD = {"variant": "hard"}
PCI = {"setting": "pci"}
DIST = {"setting": "district"}
# Fibrinolysis path: district hospital and no contraindication (a hidden stroke sends the patient to PCI).
# Doses with fibrinolysis differ from the PPCI doses (ESC 2023 ACS, Supplementary Table S10).
LYSIS_PATH = {"setting": "district", "hidden_stroke": False}
ESC_S10 = "ESC 2023 ACS guidelines, Supplementary Table S10"


def eff(time=0, flags=None, vitals=None, settle=10) -> Effects:
    return Effects(time_min=time, flags=flags or {}, vitals=vitals or {}, settle_min=settle)


def out(grade, fb, *, when=None, better=None, result=None, delay=0, time=0, flags=None, vitals=None, settle=10) -> Outcome:
    return Outcome(
        when=when or {}, grade=grade, feedback=fb, ideal_better=better, result=result,
        result_delay_min=delay, effects=eff(time, flags, vitals, settle),
    )


def opt(id, label, outcomes, *, anchor="", group=None, review=False, kw="", avail=None) -> Option:
    return Option(
        id=id, label=label, outcomes=outcomes, anchor=anchor, group=group,
        needs_review=review, keywords=kw, available_when=avail or {},
    )


def T(text, **when) -> Text:
    return Text(when=when, text=text)


NOT_IN_LECTURE = "Not covered in the 12 lectures - confirm with Dr. Mohamed"

# =========================================================================== 1. TRIAGE (orders)
TRIAGE_OPTS = [
    opt(
        "ecg", "12-lead ECG",
        [
            out("acceptable", "ECG is the key test, but it was done after the 10-minute target from first contact.",
                when={"clock_gt": 10}, better="Ideal is an ECG within 10 min of first contact (IHD: ACS = prolonged angina + ECG + troponin).",
                result="ST elevation in II, III, aVF with reciprocal ST depression in I and aVL: inferior STEMI.",
                time=5, flags={"stemi_dx": True}),
            out("ideal", "ACS is diagnosed from prolonged angina + ECG + troponin; the ECG must be done within 10 minutes of first contact and here shows an inferior STEMI.",
                result="ST elevation in II, III, aVF with reciprocal ST depression in I and aVL: inferior STEMI.",
                time=5, flags={"stemi_dx": True}),
        ],
        anchor="IHD", kw="electrocardiogram ekg st elevation",
    ),
    opt(
        "pain_history", "Focused pain history (onset, character, radiation)",
        [
            out("ideal", "A careful history is the cornerstone of diagnosing chest pain, and a tearing pain radiating to the back should make you consider dissection (Aorta lecture).",
                when=HARD, time=2, flags={"dissection_suspected": True},
                result="Sudden tearing pain, maximal at onset, going through to the back between the shoulder blades."),
            out("ideal", "A careful history is the cornerstone of diagnosing chest pain: here the pain is typical of ischaemia (pressing, built up over minutes, no back pain).",
                time=2, result="Pressing pain that built up over minutes; no back pain."),
        ],
        anchor="IHD / Aorta", kw="history symptoms onset character radiation",
    ),
    opt(
        "bp_arms", "BP in both arms and peripheral pulses",
        [
            out("ideal", "An arm BP difference above 20 mmHg and asymmetrical pulses suggest aortic dissection, which can mimic MI on the ECG (Aorta lecture). A soft early diastolic murmur suggests new aortic regurgitation.",
                when=HARD, time=3, flags={"dissection_suspected": True},
                result="Right arm 150/90, left arm 115/70 (difference 35 mmHg). Soft early diastolic murmur at the left sternal edge."),
            out("acceptable", "Reasonable in chest pain (Aorta lecture: asymmetry above 20 mmHg), but low-yield here and not time-critical.",
                better="Priority is ECG, monitoring and troponin, which drive the STEMI pathway.",
                time=3, result="Right 138/86, left 134/84; all pulses equal."),
        ],
        anchor="Aorta", kw="blood pressure pulses asymmetry both arms",
    ),
    opt(
        "troponin", "Troponin",
        [out("ideal", "Confirms myocardial necrosis (rise of cardiac biomarkers is required for the diagnosis of MI), but with ST elevation you do not wait for it.",
             time=3, delay=60, result="Troponin raised.")],
        anchor="IHD", kw="cardiac biomarker hs-troponin ck-mb",
    ),
    opt(
        "monitor", "Continuous cardiac monitoring (defibrillator at bedside)",
        [out("ideal", "Early arrhythmias, including VT/VF, are complications of STEMI, so continuous rhythm monitoring is essential.",
             time=1, result="Sinus rhythm 92, no ectopics.")],
        anchor="IHD / Arrhythmia", kw="telemetry rhythm defib",
    ),
    opt(
        "nitrate", "Sublingual nitrate (GTN)",
        [out("not_useful", "In ACS the pain is not relieved by sublingual nitrates or rest, so the response adds nothing to the diagnosis or management.",
             time=3, result="Pain unchanged.")],
        anchor="IHD", kw="gtn glyceryl trinitrate",
    ),
    opt(
        "cxr", "Chest X-ray",
        [
            out("acceptable", "A widened mediastinum is a clue to aortic dissection (Aorta lecture), but it should not delay the ECG-driven pathway.",
                when=HARD, better="Echo and BP in both arms give a faster, more specific answer.",
                time=10, flags={"dissection_suspected": True}, result="Widened mediastinum."),
            out("acceptable", "Reasonable to exclude other causes of chest pain, but it does not change the STEMI pathway.",
                better="Ideal is to prioritise ECG, monitoring and troponin.", time=10,
                result="Normal mediastinum, clear lungs."),
        ],
        anchor="Aorta / IHD", kw="x-ray radiograph cxr",
    ),
    opt(
        "echo", "Bedside echocardiography",
        [
            out("ideal", "Transthoracic echo is most useful in ascending aortic dissection and is quick and bedside (Aorta lecture); it also shows aortic regurgitation.",
                when=HARD, time=10, flags={"dissection_suspected": True},
                result="Inferior hypokinesia; dilated aortic root with a mobile flap; mild aortic regurgitation."),
            out("acceptable", "Echo shows regional wall motion abnormality (a criterion for MI) and excludes effusion, but with a clear STEMI on ECG it must not delay reperfusion.",
                better="Ideal is to proceed on the ECG diagnosis without waiting for imaging.",
                time=10, result="Inferior wall hypokinesia; no effusion."),
        ],
        anchor="IHD / Aorta", kw="echo cardiogram ultrasound heart",
    ),
    opt(
        "ct_aorta", "CT aortography",
        [
            out("ideal", "A contrast CT shows the intimal flap and the extent of the dissection (Aorta lecture): the right path in this case.",
                when=HARD, time=30,
                flags={"dissection_suspected": True, "dissection_confirmed": True},
                result="Intimal flap in the ascending aorta (type A) reaching the right coronary origin."),
            out("not_useful", "No features pointed to dissection and CT delays reperfusion by about 30 minutes.",
                better=None, time=30, result="No dissection."),
        ],
        anchor="Aorta", kw="ct angiography aortogram dissection scan",
    ),
    opt(
        "lysis_screen", "Screen for fibrinolysis contraindications (stroke, bleeding, surgery, trauma)",
        [
            out("ideal", "In a district hospital fibrinolysis is likely, so screening for absolute and relative contraindications is essential. Ischaemic stroke in the preceding 6 months is an absolute contraindication.",
                when={"setting": "district", "hidden_stroke": True}, time=2, flags={"stroke_known": True},
                result="Ischaemic stroke 4 months ago, fully recovered. (Absolute contraindication to fibrinolysis.)"),
            out("ideal", "In a district hospital fibrinolysis is likely, so screening for contraindications is essential.",
                when=DIST, time=2, result="No contraindication to fibrinolysis found."),
            out("acceptable", "Worth knowing, but PPCI is available here, so contraindications to lysis matter less.",
                when={"hidden_stroke": True}, better="Here the priority is the ECG-driven pathway.", time=2,
                flags={"stroke_known": True}, result="Ischaemic stroke 4 months ago."),
            out("acceptable", "Worth knowing, but PPCI is available here, so contraindications to lysis matter less.",
                better="Here the priority is the ECG-driven pathway.", time=2,
                result="No contraindication to fibrinolysis found."),
        ],
        anchor="IHD", kw="contraindications thrombolysis tpa stroke bleeding history",
    ),
    opt(
        "iv_bloods", "IV access and baseline bloods (CBC, renal function, glucose)",
        [out("acceptable", "Sensible baseline work, but it is not what decides the pathway.",
             better="Ideal is ECG, history, monitoring and troponin first.", time=5, result="Baseline bloods sent; glucose elevated (known diabetic).")],
        anchor="IHD", kw="cannula blood tests cbc",
    ),
    opt(
        "oxygen", "High-flow oxygen",
        [out("not_useful", "Oxygen is indicated when SpO2 is below 90% (Heart failure lecture, early-phase management); here SpO2 is 96% on room air.",
             time=2, result="SpO2 unchanged at 96-97%.")],
        anchor="Heart failure", kw="o2 mask",
    ),
    opt(
        "d_dimer", "D-dimer",
        [out("not_useful", "Not helpful: the ECG already shows ST elevation and the result would be non-specific.", time=5,
             result="D-dimer mildly raised (non-specific).")],
        anchor="IHD", kw="d dimer pulmonary embolism",
    ),
    opt(
        "ctpa", "CT pulmonary angiography",
        [out("not_useful", "No features of pulmonary embolism; 30 minutes lost while the infarct evolves.", time=30,
             result="No pulmonary embolism.")],
        anchor="IHD", kw="ct pulmonary embolism pe scan",
    ),
    opt(
        "stress_ecg", "Exercise stress ECG",
        [out("harmful", "Stress testing belongs to chronic coronary syndromes; exercising a patient with an evolving STEMI is dangerous.",
             time=15, vitals={"hr": 112, "rr": 24}, settle=5,
             result="Stopped after 1 minute: pain worse, frequent ventricular ectopics.")],
        anchor="IHD", kw="treadmill exercise test",
    ),
    opt(
        "ct_coronary", "CT coronary angiography",
        [out("not_useful", "Non-invasive coronary imaging is used to assess anatomy in stable disease; in STEMI the culprit artery is treated directly.",
             time=30, result="Study delayed; no change to management.")],
        anchor="IHD", kw="cta coronary ct",
    ),
    opt(
        "lipids", "Fasting lipid profile",
        [out("not_useful", "Useful later for secondary prevention; not now.", time=5, result="LDL raised.")],
        anchor="IHD", kw="cholesterol ldl",
    ),
    opt(
        "hba1c", "HbA1c",
        [out("not_useful", "Useful for long-term diabetic control, not for this emergency decision.", time=5, result="HbA1c 8.1%.")],
        anchor="IHD", kw="diabetes control glycated",
    ),
    opt(
        "cmr", "Cardiac MRI",
        [out("not_useful", "Slow and not needed to diagnose a STEMI.", time=45, result="Study not completed.")],
        anchor="IHD", kw="mri magnetic",
    ),
    opt(
        "abdo_us", "Abdominal ultrasound",
        [out("not_useful", "Nothing suggests an abdominal source.", time=15, result="Normal.")],
        anchor="IHD", kw="ultrasound abdomen",
    ),
    opt(
        "abg", "Arterial blood gas",
        [out("not_useful", "Normal oxygen saturation and respiratory rate; ABG adds nothing.", time=5, result="Normal.")],
        anchor="Heart failure", kw="blood gas",
    ),
    opt(
        "cultures", "Blood cultures",
        [out("not_useful", "Afebrile with no murmur: no suspicion of endocarditis.", time=5, result="Sent; no growth expected.")],
        anchor="Infective Endocarditis", kw="infection sepsis",
    ),
    opt(
        "egd", "Upper GI endoscopy",
        [out("not_useful", "Pain is typical of cardiac ischaemia; endoscopy would only delay care.", time=40, result="Not performed.")],
        anchor="IHD", kw="endoscopy gastro ulcer",
    ),
]

triage = Stage(
    id="triage",
    title="First contact: assessment",
    phase="Emergency department, 03:00",
    kind="orders",
    budget=8,
    prompt="Search for the tests and questions you want, one at a time. Each one costs time and your budget is limited.",
    narrative=[
        T(
            "03:00. Mr. Adel, 58, diabetic, hypertensive and a 20-a-day smoker, arrives with central crushing chest pain "
            "that started 2 hours ago at rest, radiating to the left arm, with sweating. Rest has not relieved it. "
            "HR 92 regular, BP 138/86, RR 20, SpO2 96% on room air, afebrile. He is sweaty and anxious; chest clear; "
            "heart sounds normal, no murmur. You are in a district hospital: the nearest cath lab is 3 hours away.",
            setting="district",
        ),
        T(
            "03:00. Mr. Adel, 58, diabetic, hypertensive and a 20-a-day smoker, arrives with central crushing chest pain "
            "that started 2 hours ago at rest, radiating to the left arm, with sweating. Rest has not relieved it. "
            "HR 92 regular, BP 138/86, RR 20, SpO2 96% on room air, afebrile. He is sweaty and anxious; chest clear; "
            "heart sounds normal, no murmur. You are in a PCI-capable hospital (cath lab on site)."
        ),
    ],
    options=TRIAGE_OPTS,
    routes=[
        Route(when={"variant": "hard", "dissection_confirmed": True}, goto="dissection_mgmt"),
        Route(when={"variant": "hard", "dissection_suspected": True}, goto="dissection_dx"),
        Route(goto="loading"),
    ],
)

# =========================================================================== 2. LOADING (multi)
HARD_LOAD = (
    "Harmful here: the tearing pain, arm BP difference and mediastinum/echo findings point to a type A aortic dissection "
    "involving the right coronary origin. Antithrombotic therapy given into a dissection leads to rupture into the pericardium."
)
TAMP = {"tamponade_trigger": True}
loading = Stage(
    id="loading",
    title="Adjunctive therapy while reperfusion is arranged",
    phase="Emergency department",
    kind="multi",
    min_select=1,
    time_min=5,
    prompt="Select everything you give now. Choose carefully: more is not better.",
    narrative=[T("The ECG shows an inferior STEMI. While you arrange reperfusion, which adjunctive therapy do you give now?")],
    options=[
        opt("aspirin300", "Aspirin 300 mg loading dose (4 x 75 mg tablets, chewed)", [
            out("harmful", HARD_LOAD, when=HARD, flags=TAMP),
            out("ideal", "DAPT starts with an aspirin loading dose of 150-300 mg orally. With the 75 mg tablet "
                         f"(Aspocid 75 mg) 300 mg is 4 tablets, chewed; the daily maintenance dose is 75-100 mg ({ESC_S10}).")],
            anchor="IHD"),
        opt("aspirin75", "Aspirin 75 mg (1 tablet)", [
            out("not_useful", "1 tablet is the daily maintenance dose, not a loading dose. STEMI needs a 150-300 mg "
                              f"loading dose: 4 x 75 mg tablets, chewed ({ESC_S10}).")],
            anchor="IHD"),
        opt("clopidogrel600", "Clopidogrel 600 mg loading dose", [
            out("harmful", HARD_LOAD, when=HARD, flags=TAMP),
            out("not_useful", "600 mg is the loading dose before primary PCI. With fibrinolysis clopidogrel is loaded with "
                              f"300 mg (75 mg if older than 75), then 75 mg daily ({ESC_S10}).",
                when=LYSIS_PATH, better=None),
            out("ideal", "Clopidogrel 600 mg or ticagrelor 180 mg is the P2Y12 loading partner of aspirin before primary PCI.")],
            anchor="IHD", group="P2Y12 inhibitor"),
        opt("clopidogrel300", "Clopidogrel 300 mg loading dose", [
            out("harmful", HARD_LOAD, when=HARD, flags=TAMP),
            out("ideal", "With fibrinolysis clopidogrel is the P2Y12 partner of aspirin: 300 mg loading dose, then 75 mg "
                         f"daily (a 75 mg loading dose if older than 75). 600 mg is the PCI dose ({ESC_S10}).",
                when=LYSIS_PATH),
            out("not_useful", "300 mg is the clopidogrel loading dose used with fibrinolysis. Before primary PCI the loading "
                              "dose is 600 mg (or ticagrelor 180 mg).")],
            anchor="IHD / ESC 2023 ACS", group="P2Y12 inhibitor", review=True),
        opt("ticagrelor180", "Ticagrelor 180 mg loading dose", [
            out("harmful", HARD_LOAD, when=HARD, flags=TAMP),
            out("not_useful", "With fibrinolysis, clopidogrel (not ticagrelor) is the P2Y12 partner of aspirin.",
                when=LYSIS_PATH),
            out("ideal", "Ticagrelor 180 mg or clopidogrel 600 mg is the P2Y12 loading partner of aspirin before primary PCI.")],
            anchor="IHD", group="P2Y12 inhibitor"),
        opt("ufh", "Unfractionated heparin 70-100 IU/kg IV bolus", [
            out("harmful", HARD_LOAD, when=HARD, flags=TAMP),
            out("not_useful", "70-100 IU/kg is the primary PCI dose. With fibrinolysis UFH is a 60 IU/kg IV bolus (max 4000 IU), "
                              f"then 12 IU/kg/h (max 1000 IU/h) for 24-48 h ({ESC_S10}).",
                when=LYSIS_PATH),
            out("ideal", "A parenteral anticoagulant is part of STEMI adjunctive therapy before primary PCI: UFH 70-100 IU/kg IV bolus or enoxaparin 0.5 mg/kg IV.")],
            anchor="IHD", group="Parenteral anticoagulant"),
        opt("ufh_lysis", "Unfractionated heparin 60 IU/kg IV bolus (max 4000 IU), then 12 IU/kg/h infusion (max 1000 IU/h)", [
            out("harmful", HARD_LOAD, when=HARD, flags=TAMP),
            out("ideal", "With fibrinolysis the anticoagulant dose is lower than for PCI: UFH 60 IU/kg IV bolus (max 4000 IU), "
                         f"then 12 IU/kg/h (max 1000 IU/h) for 24-48 h, or enoxaparin 30 mg IV then 1 mg/kg SC every 12 h ({ESC_S10}).",
                when=LYSIS_PATH),
            out("not_useful", "This is the fibrinolysis regimen. Before primary PCI UFH is given as a 70-100 IU/kg IV bolus.")],
            anchor="IHD / ESC 2023 ACS", group="Parenteral anticoagulant"),
        opt("enoxaparin", "Enoxaparin 0.5 mg/kg IV bolus", [
            out("harmful", HARD_LOAD, when=HARD, flags=TAMP),
            out("not_useful", "0.5 mg/kg IV is the primary PCI dose. With fibrinolysis enoxaparin is 30 mg IV, then 15 minutes later "
                              f"1 mg/kg SC every 12 h in patients under 75 ({ESC_S10}).",
                when=LYSIS_PATH),
            out("ideal", "A parenteral anticoagulant is part of STEMI adjunctive therapy before primary PCI: enoxaparin 0.5 mg/kg IV bolus or UFH 70-100 IU/kg.")],
            anchor="IHD", group="Parenteral anticoagulant"),
        opt("enox_lysis", "Enoxaparin 30 mg IV bolus, then 1 mg/kg SC every 12 h", [
            out("harmful", HARD_LOAD, when=HARD, flags=TAMP),
            out("ideal", "With fibrinolysis (patient under 75): enoxaparin 30 mg IV bolus, then 15 minutes later 1 mg/kg SC "
                         f"every 12 h; or UFH 60 IU/kg IV bolus then infusion ({ESC_S10}).",
                when=LYSIS_PATH),
            out("not_useful", "This is the fibrinolysis regimen. Before primary PCI enoxaparin is given as 0.5 mg/kg IV.")],
            anchor="IHD / ESC 2023 ACS", group="Parenteral anticoagulant"),
        opt("bb_iv", "Start a beta-blocker now", [
            out("acceptable", "Beta-blockers are recommended in all ACS patients.",
                better="Priority now is reperfusion and antithrombotics; start the beta-blocker once the patient is stable, on the ward.")],
            anchor="IHD"),
        opt("statin", "High-intensity statin (target LDL below 55 mg/dl)", [
            out("acceptable", "Lipid-lowering therapy with a high-intensity statin is part of ACS care (LDL target below 55 mg/dl).",
                better="It does not change the first hour; start it on the ward as part of secondary prevention.")],
            anchor="IHD"),
        opt("acei_now", "Start an ACE inhibitor now", [
            out("acceptable", "ACEI/ARB is indicated in ACS with diabetes or hypertension, as in this patient.",
                better="It is a ward-phase drug once the patient is haemodynamically stable, not part of the first-hour load.")],
            anchor="IHD"),
        opt("nsaid", "Ibuprofen for chest pain", [
            out("harmful", "NSAIDs are not recommended in cardiac disease (Heart failure lecture: NSAIDs worsen outcomes and can precipitate HF); they have no role in STEMI.")],
            anchor="Heart failure", review=True),
        opt("verapamil", "IV verapamil", [
            out("not_useful", "Not part of the STEMI adjunctive therapy listed in the IHD lecture.")],
            anchor="IHD"),
    ],
    routes=[Route(when=TAMP, goto="tamponade"), Route(goto="reperf")],
)

# =========================================================================== 3. REPERFUSION (single)
DISSECT_REPERF = (
    "Harmful: this is a type A dissection involving the right coronary origin (the ECG mimics MI, Aorta lecture). "
    "Instrumenting or lysing into it leads to rupture into the pericardium."
)
ICH_LYSIS = (
    "Absolute contraindication: ischaemic stroke within the preceding 6 months (IHD lecture)."
)
reperf = Stage(
    id="reperf",
    title="Reperfusion strategy",
    phase="Emergency department",
    kind="single",
    prompt="Choose ONE reperfusion strategy.",
    narrative=[
        T("Time is muscle. Pain is ongoing. Troponin is not back yet. You are in a district hospital: the nearest cath lab is 3 hours away, "
          "so primary PCI cannot be done within 120 minutes of diagnosis. What do you do?", setting="district"),
        T("Time is muscle. Pain is ongoing. Troponin is not back yet. The cath lab on site can perform primary PCI well within 120 minutes. What do you do?"),
    ],
    options=[
        opt("ppci", "Primary PCI (activate the cath lab / arrange transfer)", [
            out("harmful", DISSECT_REPERF, when=HARD, flags={"reperfused": "pci", "tamponade_trigger": True},
                time=20, vitals={"hr": 110, "sys": 100, "dia": 60}),
            out("ideal", "Lysis is absolutely contraindicated here (ischaemic stroke 4 months ago), so mechanical reperfusion is the answer even though the cath lab is 3 hours away.",
                when={"setting": "district", "hidden_stroke": True}, time=180,
                flags={"reperfused": "pci", "late_reperf": True},
                result="Transferred; RCA opened and stented, TIMI 3 flow. Reperfusion was late, so the infarct is larger.",
                vitals={"hr": 84, "sys": 126, "dia": 78}, settle=30),
            out("not_useful", "Primary PCI is recommended only if it can be done in under 120 minutes; with the cath lab 3 hours away, fibrinolysis is the right strategy when there is no contraindication.",
                when=DIST, time=180, flags={"reperfused": "pci", "late_reperf": True},
                result="Transferred; RCA opened and stented, but reperfusion was late.",
                vitals={"hr": 84, "sys": 126, "dia": 78}, settle=30),
            out("ideal", "Primary PCI is the preferred reperfusion when it can be done in under 120 minutes.",
                time=45, flags={"reperfused": "pci"},
                result="RCA opened and stented, TIMI 3 flow. Pain resolves; ST elevation settles.",
                vitals={"hr": 82, "sys": 128, "dia": 80}, settle=20),
        ], anchor="IHD"),
        opt("lysis", "Fibrinolysis", [
            out("harmful", DISSECT_REPERF, when=HARD, flags={"reperfused": "lysis", "tamponade_trigger": True},
                time=20, vitals={"hr": 110, "sys": 100, "dia": 60}),
            out("harmful", ICH_LYSIS + " You had identified the stroke history; fibrinolysis should have been withheld.",
                when={"setting": "district", "hidden_stroke": True, "stroke_known": True}, time=120,
                flags={"reperfused": "lysis", "ich_trigger": True},
                result="Within hours the patient becomes drowsy with right-sided weakness; CT brain shows haemorrhage."),
            out("harmful", ICH_LYSIS + " The stroke history was hidden: it is only found by asking about fibrinolysis contraindications.",
                when={"setting": "district", "hidden_stroke": True}, time=120,
                flags={"reperfused": "lysis", "ich_trigger": True},
                result="Within hours the patient becomes drowsy with right-sided weakness; CT brain shows haemorrhage."),
            out("ideal", "PPCI cannot be done in under 120 minutes, and there is no contraindication: fibrinolysis is recommended.",
                when={"setting": "district", "lysis_failed": True}, time=90, flags={"reperfused": "lysis"},
                result="At 90 minutes ST elevation has fallen by less than half and the pain continues: fibrinolysis has failed."),
            out("ideal", "PPCI cannot be done in under 120 minutes, and there is no contraindication: fibrinolysis is recommended.",
                when=DIST, time=90, flags={"reperfused": "lysis"},
                result="At 90 minutes ST elevation has fallen by more than half: reperfused.",
                vitals={"hr": 84, "sys": 128, "dia": 80}, settle=30),
            out("acceptable", "It reperfuses, but PPCI is available in under 120 minutes and is the preferred strategy.",
                better="Ideal is primary PCI when it can be done in under 120 minutes.",
                time=90, flags={"reperfused": "lysis"},
                result="At 90 minutes ST elevation has fallen by more than half: reperfused.",
                vitals={"hr": 84, "sys": 128, "dia": 80}, settle=30),
        ], anchor="IHD"),
        opt("wait_trop", "Wait for the troponin result before deciding", [
            out("harmful", "STEMI is diagnosed from symptoms and ECG; the aim is to restore flow as soon as possible, so you never wait for biomarkers. About an hour of myocardium was lost.",
                time=60, flags={"waited": True},
                result="One hour passes. Troponin returns raised. The infarct has extended.")],
            anchor="IHD", avail={"waited": False}),
        opt("medical_only", "Medical therapy only and observe in the CCU", [
            out("harmful", "STEMI needs reperfusion; medical therapy alone leaves the artery occluded.",
                time=60, flags={"waited": True},
                result="One hour passes. The pain persists and the infarct has extended.")],
            anchor="IHD", avail={"waited": False}),
        opt("ct_first", "CT aortography first, to exclude dissection before any reperfusion", [
            out("ideal", "A good instinct: the findings fit a type A dissection and CT confirms it before any reperfusion or antithrombotic is given.",
                when=HARD, time=30, flags={"dissection_suspected": True, "dissection_confirmed": True},
                result="Intimal flap in the ascending aorta (type A) reaching the right coronary origin."),
            out("not_useful", "Nothing points to dissection here; 30 minutes of delay to reperfusion is not justified.",
                time=30, result="No dissection.", flags={"waited": True}),
        ], anchor="Aorta", avail={"waited": False}),
    ],
    justification=Justification(
        prompt="In 2-3 lines, justify your reperfusion decision.",
        rubric=[
            T("Mentions an inferior STEMI that needs reperfusion; primary PCI preferred because it can be done within 120 minutes of diagnosis (cath lab on site).",
              variant="standard", setting="pci"),
            T("Mentions that PPCI cannot be done within 120 minutes (cath lab 3 hours away), so fibrinolysis, after checking contraindications.",
              setting="district", hidden_stroke=False),
            T("Mentions that a stroke within 6 months is an absolute contraindication to fibrinolysis, so mechanical reperfusion (transfer for PPCI) despite the delay.",
              setting="district", hidden_stroke=True),
            T("Mentions features of aortic dissection (tearing pain, BP difference above 20 mmHg, widened mediastinum/echo), and that reperfusion/antithrombotics are dangerous before CT excludes it.",
              variant="hard"),
        ],
    ),
    routes=[
        Route(when=TAMP, goto="tamponade"),
        Route(when={"dissection_confirmed": True}, goto="dissection_mgmt"),
        Route(when={"ich_trigger": True}, goto="ich"),
        Route(when={"reperfused": "lysis"}, goto="post_lysis"),
        Route(when={"reperfused": "pci"}, goto="vf"),
        Route(goto="reperf"),
    ],
)

# =========================================================================== 3b. AFTER FIBRINOLYSIS
# Fibrinolysis is a bridge, not the end of treatment: transfer to a PCI centre, angiography 2-24 h after
# successful lysis, rescue PCI at once if it fails (ESC 2023 ACS, Table 3 definitions; Dr. Mohamed's
# design, Stage 3 path B "fibrinolysis + transfer to a PCI centre").
FAILED = {"lysis_failed": True}
post_lysis = Stage(
    id="post_lysis",
    title="After fibrinolysis: what next?",
    phase="Emergency department, 90 minutes after fibrinolysis",
    kind="single",
    prompt="Choose ONE next step.",
    narrative=[
        T("90 minutes after fibrinolysis the pain continues and ST elevation has fallen by less than half. What now?",
          lysis_failed=True),
        T("90 minutes after fibrinolysis the pain has settled and ST elevation has fallen by more than half: "
          "fibrinolysis has worked. What now?"),
    ],
    options=[
        opt("pl_angio", "Transfer to a PCI centre for coronary angiography within 2-24 hours", [
            out("not_useful", "Fibrinolysis has failed (ST elevation down by less than 50% at 90 minutes), so the artery is still "
                              "closed: rescue PCI is needed now, not a routine angiogram within 2-24 hours.",
                when=FAILED, flags={"after_lysis": "angio"},
                result="The patient is transferred, but the artery stays closed for hours; the infarct extends."),
            out("ideal", "Fibrinolysis is a bridge, not the end of treatment. After successful lysis the patient is transferred "
                         "to a PCI-capable centre for angiography and PCI of the culprit artery 2-24 hours later (ESC 2023 ACS).",
                flags={"after_lysis": "angio"},
                result="Angiography the next morning: culprit RCA lesion stented, TIMI 3 flow."),
        ], anchor="IHD / ESC 2023 ACS", review=True),
        opt("pl_rescue", "Immediate transfer for rescue PCI", [
            out("ideal", "ST elevation fell by less than 50% at 90 minutes: fibrinolysis has failed, so rescue PCI is done at "
                         "once (ESC 2023 ACS).",
                when=FAILED, flags={"after_lysis": "rescue"},
                result="Rescue PCI: occluded RCA opened and stented, TIMI 3 flow.",
                vitals={"hr": 84, "sys": 126, "dia": 78}, settle=30),
            out("acceptable", "Angiography is needed, but fibrinolysis has worked, so it is planned within 2-24 hours rather "
                              "than as an emergency.",
                better="Ideal is transfer for angiography 2-24 hours after successful fibrinolysis; rescue PCI is for failed lysis.",
                flags={"after_lysis": "angio"},
                result="Angiography: culprit RCA lesion stented, TIMI 3 flow."),
        ], anchor="IHD / ESC 2023 ACS", review=True),
        opt("pl_medical", "Medical therapy is enough; no angiography", [
            out("harmful", "Fibrinolysis does not treat the culprit lesion. Every patient is transferred to a PCI centre after "
                           "fibrinolysis: angiography 2-24 hours after success, rescue PCI at once after failure (ESC 2023 ACS).",
                flags={"after_lysis": "none"},
                result="Day 2: recurrent chest pain with new ST elevation in II, III, aVF: re-infarction. He is transferred for urgent angiography."),
        ], anchor="IHD / ESC 2023 ACS"),
        opt("pl_relysis", "Repeat fibrinolysis", [
            out("harmful", "Repeating fibrinolysis is not recommended: failed lysis is treated with rescue PCI, and successful "
                           "lysis is followed by angiography (ESC 2023 ACS).",
                flags={"after_lysis": "relysis"},
                result="Bleeding from the cannula sites; the artery is still untreated and he is transferred for angiography."),
        ], anchor="IHD / ESC 2023 ACS"),
    ],
    routes=[Route(goto="vf")],
)

# =========================================================================== 4. DISSECTION (hard)
dissection_dx = Stage(
    id="dissection_dx",
    title="This may not be a simple STEMI",
    phase="Emergency department",
    kind="single",
    prompt="Choose your next step.",
    narrative=[T(
        "The ECG shows an inferior STEMI, but the other findings do not fit a routine MI: the pain was sudden and tearing, "
        "the arm blood pressures differ, and the imaging you obtained is abnormal. The patient is still in pain. What is your next step?"
    )],
    options=[
        opt("ct_now", "CT aortography now", [
            out("ideal", "Dissection can mimic MI on the ECG; confirm with CT/echo before any reperfusion or antithrombotic therapy.",
                time=30, flags={"dissection_confirmed": True},
                result="Intimal flap in the ascending aorta (type A) reaching the right coronary origin.")],
            anchor="Aorta"),
        opt("dx_ppci", "Proceed to primary PCI", [
            out("harmful", DISSECT_REPERF, flags={"tamponade_trigger": True, "reperfused": "pci"}, time=20,
                vitals={"hr": 110, "sys": 100, "dia": 60})],
            anchor="Aorta"),
        opt("dx_lysis", "Give fibrinolysis", [
            out("harmful", "Aortic dissection is an absolute contraindication to fibrinolysis (IHD lecture); it would extend the dissection and rupture into the pericardium.",
                flags={"tamponade_trigger": True, "reperfused": "lysis"}, time=20, vitals={"hr": 110, "sys": 100, "dia": 60})],
            anchor="IHD"),
        opt("dx_load", "Load aspirin and heparin first, then decide", [
            out("harmful", "Antithrombotics given into a dissection lead to rupture into the pericardium.",
                flags={"tamponade_trigger": True}, time=10, vitals={"hr": 110, "sys": 100, "dia": 60})],
            anchor="Aorta"),
        opt("dx_wait", "Repeat the ECG and troponin in 60 minutes", [
            out("not_useful", "Dissection mortality is 1-2% per hour; imaging cannot wait.",
                time=60, flags={"dissection_confirmed": True},
                result="One hour is lost; CT then shows a type A dissection.")],
            anchor="Aorta"),
    ],
    justification=Justification(
        prompt="In 2-3 lines, explain what made you reconsider the diagnosis.",
        rubric=[T("Names tearing pain / BP difference above 20 mmHg / new aortic regurgitation murmur or widened mediastinum as suggesting dissection, "
                  "and says STEMI therapy (antithrombotics, PCI, lysis) is dangerous until dissection is excluded.")],
    ),
    routes=[Route(when=TAMP, goto="tamponade"), Route(goto="dissection_mgmt")],
)

dissection_mgmt = Stage(
    id="dissection_mgmt",
    title="Type A aortic dissection: management",
    phase="Emergency department",
    kind="multi",
    time_min=10,
    prompt="Select the actions you take now.",
    narrative=[T("CT confirms a type A aortic dissection reaching the right coronary origin, which explains the inferior ST elevation. Pain is severe and BP is 150/90 with HR 92. What do you do?")],
    options=[
        opt("bb_target", "IV beta-blocker titrated to HR 60 and SBP 120", [
            out("ideal", "Beta-blockers (with vasodilators if needed) reduce shear forces on the aortic wall; target HR 60 and SBP 120.",
                vitals={"hr": 62, "sys": 120, "dia": 70}, settle=15)],
            anchor="Aorta"),
        opt("surg", "Urgent cardiothoracic surgery (resect and replace the ascending aorta)", [
            out("ideal", "Urgent surgery is required for type A dissections.", time=0)],
            anchor="Aorta"),
        opt("opioid", "IV opioid analgesia", [
            out("acceptable", "Pain control reduces the catecholamine surge and shear stress.",
                better="The decisive actions are heart-rate/BP control and urgent surgery.")],
            anchor="Aorta", review=True),
        opt("monitor_lines", "IV access with continuous BP, rhythm and urine output monitoring", [
            out("acceptable", "Initial therapy includes IV lines and monitoring of rhythm, BP and urine output.",
                better="Do this alongside the decisive actions: beta-blocker control and urgent surgery.")],
            anchor="Aorta"),
        opt("dm_asp", "Aspirin and heparin for the STEMI", [
            out("harmful", "Antithrombotics are dangerous in an aortic dissection.", flags=TAMP)],
            anchor="Aorta"),
        opt("dm_ppci", "Primary PCI of the right coronary artery", [
            out("harmful", "PCI instruments a dissected root and can precipitate rupture; the culprit is the aorta, not a coronary thrombus.", flags=TAMP)],
            anchor="Aorta"),
        opt("dm_lysis", "Fibrinolysis", [
            out("harmful", "Aortic dissection is an absolute contraindication to fibrinolysis.", flags=TAMP)],
            anchor="IHD"),
        opt("medical_only2", "Medical management only, no surgery", [
            out("harmful", "Medical therapy alone is for uncomplicated type B dissections; type A needs surgery.")],
            anchor="Aorta"),
    ],
    routes=[Route(when=TAMP, goto="tamponade"), Route(goto="discharge_other")],
)

tamponade = Stage(
    id="tamponade",
    role="rescue",
    forfeits=["dissection_mgmt"],
    title="Complication: rupture into the pericardium",
    phase="Emergency department",
    kind="multi",
    time_min=5,
    on_enter=eff(vitals={"hr": 128, "sys": 70, "dia": 40, "rr": 28, "spo2": 92, "rhythm": "Sinus tachycardia"}, settle=1),
    prompt="Select the actions you take now.",
    narrative=[T("Minutes later: BP 70/40, HR 128, raised JVP and muffled heart sounds. The dissection has ruptured into the pericardium (Beck's triad). Not game over: manage it.")],
    options=[
        opt("tp_echo", "Urgent bedside echo", [
            out("ideal", "Echo is performed urgently when tamponade is suspected and also shows the aortic root.",
                time=5, result="Large pericardial effusion with right ventricular diastolic collapse.")],
            anchor="Pericardial"),
        opt("tp_surg", "Emergency cardiothoracic surgery (aortic repair and pericardial drainage)", [
            out("ideal", "The cause is a type A dissection, which needs urgent surgery (Aorta lecture).",
                vitals={"hr": 100, "sys": 100, "dia": 60}, settle=15)],
            anchor="Aorta"),
        opt("tp_pericardiocentesis", "Echo-guided pericardiocentesis as a bridge", [
            out("acceptable", "Emergency echo-guided drainage is life-saving in tamponade (Pericardial lecture).",
                better="Because the source is a ruptured type A dissection, definitive surgery is the ideal.",
                vitals={"hr": 112, "sys": 90, "dia": 55}, settle=10)],
            anchor="Pericardial", review=True),
        opt("tp_fluids", "Volume expansion and oxygen", [
            out("acceptable", "Supportive measures in tamponade include oxygen and volume expansion.",
                better="They only buy time; relief of tamponade and surgery are the ideal.")],
            anchor="Pericardial"),
        opt("tp_heparin", "Heparin and continue PCI", [
            out("harmful", "More antithrombotic therapy into a ruptured dissection worsens bleeding.")],
            anchor="Aorta"),
        opt("tp_diuretic", "IV diuretic to reduce the raised JVP", [
            out("harmful", "Tamponade depends on filling pressure; lowering preload worsens the shock.")],
            anchor="Pericardial", review=True),
    ],
    routes=[Route(goto="discharge_other")],
)

# =========================================================================== 5. ICH (consequence)
ich = Stage(
    id="ich",
    role="rescue",
    forfeits=["ward"],
    title="Complication: intracranial haemorrhage",
    phase="CCU",
    kind="multi",
    time_min=5,
    prompt="Select the actions you take now.",
    narrative=[T("Within hours the patient becomes drowsy with right-sided weakness. CT brain shows an intracranial haemorrhage after fibrinolysis in a patient with a stroke 4 months ago.")],
    options=[
        opt("ich_stop", "Stop all antithrombotic and fibrinolytic therapy", [
            out("ideal", "Treat the haemorrhage by withholding further antithrombotic therapy.")],
            anchor=NOT_IN_LECTURE, review=True),
        opt("ich_icu", "Urgent neurosurgical/neurology referral and ICU monitoring", [
            out("ideal", "A haemorrhage with focal deficit needs specialist care and monitoring.")],
            anchor=NOT_IN_LECTURE, review=True),
        opt("ich_heparin", "Continue the heparin infusion", [
            out("harmful", "Continuing anticoagulation feeds an intracranial bleed.")],
            anchor=NOT_IN_LECTURE, review=True),
        opt("ich_observe", "Reassure and observe on the ward", [
            out("not_useful", "A drowsy patient with a new deficit and a bleed needs ICU-level monitoring.")],
            anchor=NOT_IN_LECTURE, review=True),
    ],
    routes=[Route(goto="discharge_other")],
)

# =========================================================================== 6. VF
vf = Stage(
    id="vf",
    role="complication",
    title="Complication: ventricular fibrillation",
    phase="CCU, a few hours after reperfusion",
    kind="single",
    on_enter=eff(vitals={"hr": 0, "sys": 0, "dia": 0, "rr": 0, "spo2": 70, "rhythm": "VF"}, settle=1),
    prompt="Choose ONE immediate action.",
    narrative=[T("A few hours after reperfusion the monitor alarms: ventricular fibrillation. The patient is unresponsive with no pulse.")],
    options=[
        opt("vf_defib", "CPR and immediate defibrillation", [
            out("ideal", "VF means no cardiac output: emergency CPR and defibrillation are mandatory. Ischaemia and electrolytes are corrected afterwards.",
                time=2, flags={"shocks": 1}, result="Sinus rhythm returns after one shock.",
                vitals={"hr": 88, "sys": 118, "dia": 72, "rr": 18, "spo2": 96, "rhythm": "Sinus"}, settle=5)],
            anchor="Arrhythmia"),
        opt("vf_sync", "Synchronized cardioversion", [
            out("harmful", "Synchronized cardioversion is for organised rhythms; VF has no QRS complexes to synchronise to, so the shock is delayed and the delay costs shocks.",
                time=6, flags={"shocks": 3}, result="Sinus rhythm returns only after three shocks and a delay.",
                vitals={"hr": 90, "sys": 110, "dia": 68, "rr": 18, "spo2": 95, "rhythm": "Sinus"}, settle=8)],
            anchor="Arrhythmia"),
        opt("vf_amio", "Check electrolytes and give amiodarone first", [
            out("not_useful", "Correcting triggers (ischaemia, electrolytes) is done after rescue; in VF CPR and defibrillation come first, and delay costs shocks.",
                time=6, flags={"shocks": 3}, result="Sinus rhythm returns only after three shocks and a delay.",
                vitals={"hr": 90, "sys": 110, "dia": 68, "rr": 18, "spo2": 95, "rhythm": "Sinus"}, settle=8)],
            anchor="Arrhythmia"),
        opt("vf_wait", "Observe: the rhythm may self-terminate", [
            out("harmful", "VF is ominous: no cardiac output and no blood pressure. Waiting costs minutes of brain and heart perfusion.",
                time=8, flags={"shocks": 4}, result="Sinus rhythm returns only after four shocks and a long delay.",
                vitals={"hr": 92, "sys": 100, "dia": 62, "rr": 18, "spo2": 94, "rhythm": "Sinus"}, settle=8)],
            anchor="Arrhythmia"),
    ],
    routes=[Route(goto="ward")],
)

# =========================================================================== 7. WARD
ward = Stage(
    id="ward",
    title="After reperfusion: in-hospital care",
    phase="CCU / ward, day 1-2",
    kind="multi",
    time_min=30,
    prompt="Select everything you start or do.",
    narrative=[T("The patient is stable, pain-free and in sinus rhythm. Which in-hospital measures do you take?")],
    options=[
        opt("w_bb", "Oral beta-blocker", [
            out("ideal", "Beta-blockers are given in all ACS patients, especially if LVEF is below 40%.")], anchor="IHD"),
        opt("w_statin", "High-intensity statin (target LDL below 55 mg/dl)", [
            out("ideal", "High-intensity statin therapy to reach LDL below 55 mg/dl is part of ACS therapy.")], anchor="IHD"),
        opt("w_acei", "ACE inhibitor (or ARB)", [
            out("ideal", "ACEI/ARB is indicated in ACS with heart failure, EF 40% or less, diabetes or hypertension; this patient is diabetic and hypertensive.")],
            anchor="IHD"),
        opt("w_echo", "Echocardiography to assess LV function", [
            out("ideal", "Echo assesses wall motion and LV systolic function, which guides therapy.",
                time=10, result="Inferior wall hypokinesia; LVEF about 40%.")],
            anchor="IHD"),
        opt("w_stop_asp", "Stop aspirin now that the pain has gone", [
            out("harmful", "DAPT is continued for 12 months after ACS.")], anchor="IHD"),
        opt("w_nsaid", "Ibuprofen for residual chest wall ache", [
            out("harmful", "NSAIDs are not recommended in cardiac patients (Heart failure lecture).")],
            anchor="Heart failure", review=True),
        opt("w_ccb", "Calcium channel blocker instead of the beta-blocker", [
            out("not_useful", "Beta-blockers, not calcium antagonists, are listed as additional therapy for ACS.")],
            anchor="IHD"),
    ],
    routes=[Route(when={"day3_trigger": True}, goto="day3"), Route(goto="discharge")],
)

# =========================================================================== 8. DAY 3 COMPLICATION
day3 = Stage(
    id="day3",
    role="complication",
    title="Day 3: sudden deterioration",
    phase="Ward, day 3",
    kind="multi",
    time_min=15,
    on_enter=eff(vitals={"hr": 118, "sys": 85, "dia": 50, "rr": 28, "spo2": 86, "rhythm": "Sinus tachycardia"}, settle=1),
    prompt="Select the actions you take now.",
    narrative=[T("Day 3: sudden breathlessness. HR 118, BP 85/50, SpO2 86%, crackles throughout and a new loud pansystolic apical murmur radiating to the axilla.")],
    options=[
        opt("d3_echo", "Urgent bedside echo", [
            out("ideal", "Urgent echo is recommended in cardiogenic shock; it identifies the mechanical cause.",
                time=10, result="Flail posterior mitral leaflet from papillary muscle rupture; severe MR; LVEF 40%; intact septum.")],
            anchor="Heart failure / Valvular 1"),
        opt("d3_o2", "Oxygen / non-invasive ventilation", [
            out("ideal", "Oxygen or ventilatory support is indicated in acute HF with SpO2 below 90%.",
                vitals={"spo2": 92}, settle=10)],
            anchor="Heart failure"),
        opt("d3_nor", "Noradrenaline (vasopressor)", [
            out("ideal", "In cardiogenic shock a vasopressor (norepinephrine preferably) or an inotrope supports the pressure.",
                vitals={"sys": 98, "dia": 58, "hr": 112}, settle=10)],
            anchor="Heart failure", group="Vasopressor / inotrope"),
        opt("d3_dobu", "Dobutamine (inotrope)", [
            out("ideal", "An inotrope such as dobutamine may be given in hypotension with hypoperfusion; a vasopressor or an inotrope both satisfy this step.",
                vitals={"sys": 96, "dia": 56, "hr": 114}, settle=10)],
            anchor="Heart failure", group="Vasopressor / inotrope"),
        opt("d3_iabp", "Intra-aortic balloon pump as a bridge", [
            out("ideal", "Short-term mechanical circulatory support is a bridge to definitive surgery in cardiogenic shock.")],
            anchor="Heart failure"),
        opt("d3_surg", "Urgent cardiothoracic surgery referral (mitral valve repair/replacement)", [
            out("ideal", "Acute severe MR from papillary muscle rupture needs urgent surgery before irreversible LV dysfunction; repair is usually preferred.")],
            anchor="Valvular 1"),
        opt("d3_diuretic", "IV loop diuretic", [
            out("acceptable", "Diuretics relieve pulmonary congestion in acute MR.",
                better="First support the pressure with a vasopressor or inotrope; diuresis in shock can lower pressure further.")],
            anchor="Valvular 1"),
        opt("d3_vasodil", "IV nitroprusside or nitroglycerin now", [
            out("harmful", "Vasodilators are used for afterload reduction only once SBP is above 90 mmHg; here it is 85, so they would deepen the shock.",
                vitals={"sys": 68, "dia": 40}, settle=5)],
            anchor="Heart failure / Valvular 1"),
        opt("d3_bb", "Up-titrate the beta-blocker", [
            out("harmful", "Beta-blockers are not started or increased in cardiogenic shock.",
                vitals={"sys": 72, "dia": 44, "hr": 100}, settle=5)],
            anchor="Heart failure", review=True),
        opt("d3_cath", "Repeat urgent coronary angiography and PCI", [
            out("not_useful", "The problem is mechanical (ruptured papillary muscle), not a re-occluded artery.")],
            anchor="IHD", review=True),
    ],
    routes=[Route(goto="day3_rank")],
)

day3_rank = Stage(
    id="day3_rank",
    role="complication",
    title="Sequence your priorities",
    phase="Ward, day 3",
    kind="rank",
    prompt="Drag these into the order you would do them, first to last.",
    narrative=[T("Before handover to the cardiothoracic team, put your priorities in order.")],
    options=[
        opt("r_surg", "Urgent surgical referral", [out("ideal", "Definitive treatment.")], anchor="Valvular 1"),
        opt("r_iabp", "Balloon pump bridge", [out("ideal", "Bridge to surgery.")], anchor="Heart failure"),
        opt("r_nor", "Vasopressor or inotrope", [out("ideal", "Support the pressure.")], anchor="Heart failure"),
        opt("r_echo", "Urgent echo", [out("ideal", "Define the cause.")], anchor="Heart failure"),
        opt("r_o2", "Oxygen / NIV", [out("ideal", "Treat hypoxia.")], anchor="Heart failure"),
    ],
    rank_ideal=["r_o2", "r_nor", "r_echo", "r_iabp", "r_surg"],
    routes=[Route(goto="discharge")],
)

# =========================================================================== 9. DISCHARGE
HF_NOTE = (
    " Heart failure terms follow ESC 2026: HFrEF is LVEF below 50% (there is no HFmrEF category); "
    "the lecture lists HFmrEF as 41-49%. LVEF 40% is HFrEF under both."
)
discharge = Stage(
    id="discharge",
    title="Discharge planning",
    phase="Ward, discharge",
    kind="multi",
    prompt="Select everything that belongs in the discharge plan.",
    narrative=[T("Discharge echo shows LVEF 40%. Which items belong in the discharge plan?")],
    options=[
        opt("dc_dapt", "Aspirin + P2Y12 inhibitor (DAPT) for 12 months", [
            out("ideal", "DAPT (aspirin + P2Y12 inhibitor) is continued for 12 months after ACS.")], anchor="IHD"),
        opt("dc_mra", "Mineralocorticoid receptor antagonist (spironolactone/eplerenone)", [
            out("ideal", "MRAs are recommended in HFrEF on top of an ACE inhibitor and beta-blocker, and in ACS when EF is 40% or less." + HF_NOTE)],
            anchor="Heart failure / IHD"),
        opt("dc_sglt2", "SGLT2 inhibitor (dapagliflozin/empagliflozin)", [
            out("ideal", "SGLT2 inhibitors are recommended in HFrEF." + HF_NOTE)], anchor="Heart failure"),
        opt("dc_lifestyle", "Smoking cessation, cardiac rehabilitation and diabetes/BP control", [
            out("ideal", "Smoking cessation is potentially the most effective preventive measure; structured cardiac rehabilitation, HbA1c below 7% and BP control complete secondary prevention.")],
            anchor="IHD"),
        opt("dc_icd", "ICD before discharge", [
            out("not_useful", "VF here was triggered by acute ischaemia, which reperfusion removed; an ICD before discharge is not indicated.")],
            anchor="Arrhythmia / Heart failure"),
        opt("dc_hfmref", "Record the diagnosis as heart failure with mildly reduced EF (HFmrEF)", [
            out("not_useful", "LVEF 40% is HFrEF under both the lecture and ESC 2026." + HF_NOTE)],
            anchor="Heart failure"),
        opt("dc_nsaid", "Ibuprofen as needed for pain", [
            out("harmful", "NSAIDs and COX-2 inhibitors are not recommended in HFrEF.")], anchor="Heart failure"),
        opt("dc_stop_dapt", "Stop the P2Y12 inhibitor at 1 month", [
            out("harmful", "DAPT should continue for 12 months.")], anchor="IHD"),
    ],
    routes=[Route(goto="END")],
)

# Discharge after an intracranial haemorrhage or aortic surgery cannot reuse the STEMI plan (no DAPT for
# 12 months after ICH, no stent after aortic repair). Its content must be written and approved by
# Dr. Mohamed against ESC, so for now these paths end in an unscored discharge step.
discharge_other = Stage(
    id="discharge_other",
    title="Discharge",
    phase="Ward, discharge",
    kind="info",
    prompt="Read the outcome, then continue to your review.",
    narrative=[
        T("The haemorrhage has been managed in the ICU. Discharge after an intracranial haemorrhage in a patient with a recent "
          "STEMI (when to restart antiplatelet therapy, when to do angiography, secondary prevention) is planned jointly by "
          "neurology and cardiology. This step is not scored in this version of the case.", ich_trigger=True),
        T("The aorta has been repaired and the patient recovers on the cardiothoracic ward. Discharge after type A dissection "
          "surgery (blood pressure targets, imaging follow-up) is planned by the cardiothoracic team. This step is not scored "
          "in this version of the case."),
    ],
    routes=[Route(goto="END")],
)

# =========================================================================== case
CASE1 = CaseSpec(
    id="case1_chest_pain_3am",
    title="Chest pain at 3 a.m.",
    start_stage="triage",
    arrival_vitals={"hr": 92, "sys": 138, "dia": 86, "rr": 20, "spo2": 96, "temp": 36.8, "rhythm": "Sinus"},
    stages={
        s.id: s
        for s in [triage, loading, reperf, post_lysis, dissection_dx, dissection_mgmt, tamponade, ich, vf, ward, day3,
                  day3_rank, discharge, discharge_other]
    },
)


def review_flags() -> list[tuple[str, str, str]]:
    """Options whose grading is not directly from a lecture (for Dr. Mohamed)."""
    return [(s.id, o.id, o.label) for s in CASE1.stages.values() for o in s.options if o.needs_review]
