from app.models import Analysis, ClaimCase
from app.schemas import EscalationChecklistOut, EscalationStep


def build_escalation_checklist(
    case: ClaimCase,
    latest_analysis: Analysis | None,
    language: str = "en",
) -> EscalationChecklistOut:
    """Build India-specific 3-tier grievance & Ombudsman escalation checklist in en, hi, or te."""
    missing = list(latest_analysis.missing_information) if latest_analysis else []

    if language == "hi":
        base_docs = [
            "पॉलिसी धाराओं और दावा संख्या का उल्लेख करता हुआ हस्ताक्षरित अपील पत्र",
            "बीमा पॉलिसी शेड्यूल और पॉलिसी शर्तों की प्रति",
            "बीमा कंपनी का दावा अस्वीकृति / निरस्तीकरण पत्र",
            "सभी अस्पताल/मरम्मत बिल, डिस्चार्ज सारांश और जांच रिपोर्ट (लागू होने पर)",
        ]
        if missing:
            base_docs.extend([f"अतिरिक्त साक्ष्य: {m}" for m in missing[:4]])
        steps = [
            EscalationStep(
                step_number=1,
                stage="बीमा कंपनी आंतरिक शिकायत (GRO)",
                title="बीमा कंपनी के शिकायत निवारण अधिकारी (GRO) को लिखित अपील भेजें",
                description="अपना साक्ष्य-आधारित अपील पत्र और सहायक दस्तावेज़ बीमा कंपनी के GRO को आधिकारिक ईमेल या पोर्टल से भेजें और पावती संख्या सुरक्षित रखें।",
                timeline="बीमा कंपनी को 3 कार्यदिवसों में पावती देनी होगी और 15 दिनों में समाधान करना होगा (IRDAI पॉलिसीधारक हित संरक्षण विनियम)।",
                official_channel="बीमा कंपनी का नामित शिकायत निवारण अधिकारी (GRO) ईमेल / शाखा / ऑनलाइन पोर्टल",
                eligibility_and_limits="IRDAI या लोकपाल के पास जाने से पहले सभी पॉलिसीधारकों के लिए अनिवार्य पहला चरण।",
                required_documents=base_docs,
                attention_flag="जमा करने की तारीख और संदर्भ संख्या का प्रमाण रखें; GRO शिकायत के 30 दिनों तक समाधान न होने पर लोकपाल पात्रता शुरू होती है।",
            ),
            EscalationStep(
                step_number=2,
                stage="IRDAI बीमा भरोसा (IGMS)",
                title="अनसुलझी शिकायत को IRDAI बीमा भरोसा पर दर्ज करें",
                description="यदि बीमा कंपनी 15 दिनों में जवाब न दे या असंतोषजनक उत्तर दे, तो IRDAI के बीमा भरोसा पोर्टल पर शिकायत दर्ज करें।",
                timeline="GRO को भेजने के 15 दिन बाद या असंतोषजनक उत्तर मिलने पर तुरंत दर्ज करें।",
                official_channel="https://bimabharosa.irdai.gov.in | टोल-फ्री: 155255 या 1800 4254 732 | complaints@irdai.gov.in",
                eligibility_and_limits="बीमा कंपनी की अनुपालना ट्रैक करने का निःशुल्क सरकारी पोर्टल; IRDAI समाधान में सहायता करता है पर मुआवजा निर्णय नहीं देता।",
                required_documents=[
                    "GRO शिकायत संदर्भ संख्या और जमा करने का प्रमाण",
                    "GRO उत्तर की प्रति (यदि प्राप्त हुई हो)",
                    "पॉलिसी और अस्वीकृति पत्र की प्रतियां",
                ],
                attention_flag=None,
            ),
            EscalationStep(
                step_number=3,
                stage="बीमा लोकपाल (Insurance Ombudsman)",
                title="अधिकार क्षेत्र के बीमा लोकपाल के समक्ष शिकायत दर्ज करें",
                description="यदि बीमा कंपनी से संपर्क के 30 दिनों बाद भी समाधान न हो या आप अंतिम निर्णय से असंतुष्ट हों, तो बीमा लोकपाल में निःशुल्क शिकायत दर्ज करें।",
                timeline="अंतिम अस्वीकृति/आदेश की तिथि से 1 वर्ष के भीतर दर्ज करना अनिवार्य है।",
                official_channel="Council for Insurance Ombudsmen: https://www.cioins.co.in (Form VI-A / ऑनलाइन पोर्टल)",
                eligibility_and_limits="आर्थिक क्षेत्राधिकार ₹50 लाख तक (दावा + मुआवजा सहित)। व्यक्तिगत पॉलिसियों पर लागू; मामला किसी न्यायालय, उपभोक्ता फोरम या मध्यस्थ के समक्ष लंबित नहीं होना चाहिए।",
                required_documents=[
                    "Form VI-A / लोकपाल शिकायत फ़ॉर्म",
                    "बीमा कंपनी को किए गए आवेदन और अंतिम उत्तर की प्रति (या 30 दिन बीतने का प्रमाण)",
                    "पॉलिसी, अस्वीकृति पत्र और चिकित्सा/दावा रिकॉर्ड",
                ],
                attention_flag="अंतिम अस्वीकृति तिथि से 1 वर्ष की सख्त समय-सीमा।",
            ),
        ]
    elif language == "te":
        base_docs = [
            "పాలసీ నిబంధనలు మరియు క్లెయిమ్ నంబర్ పేర్కొంటూ సంతకం చేసిన అప్పీల్ లేఖ",
            "బీమా పాలసీ షెడ్యూల్ మరియు పాలసీ నిబంధనల నకలు",
            "బీమా సంస్థ క్లెయిమ్ తిరస్కరణ లేఖ నకలు",
            "అన్ని ఆసుపత్రి/మరమ్మతు బిల్లులు, డిశ్చార్జ్ సారాంశం మరియు డయాగ్నొస్టిక్ రిపోర్టులు",
        ]
        if missing:
            base_docs.extend([f"అదనపు ఆధారం: {m}" for m in missing[:4]])
        steps = [
            EscalationStep(
                step_number=1,
                stage="బీమా సంస్థ అంతర్గత ఫిర్యాదు (GRO)",
                title="బీమా సంస్థ ఫిర్యాదు పరిష్కార అధికారి (GRO)కి లిఖితపూర్వక అప్పీల్ సమర్పించండి",
                description="మీ ఆధారాలతో కూడిన అప్పీల్ లేఖ మరియు పత్రాలను బీమా సంస్థ GRO అధికారిక ఇమెయిల్ లేదా పోర్టల్ ద్వారా పంపి, రసీదు నంబర్‌ను భద్రపరచండి.",
                timeline="బీమా సంస్థ 3 పని దినాల్లో రసీదు ఇచ్చి 15 రోజుల్లో పరిష్కరించాలి (IRDAI నిబంధనలు).",
                official_channel="బీమా సంస్థ నియమించిన Grievance Redressal Officer (GRO) ఇమెయిల్ / శాఖ / ఆన్‌లైన్ పోర్టల్",
                eligibility_and_limits="IRDAI లేదా అంబుడ్స్‌మన్‌ను సంప్రదించే ముందు పాలసీదారులందరికీ తప్పనిసరి మొదటి దశ.",
                required_documents=base_docs,
                attention_flag="సమర్పించిన తేదీ మరియు రిఫరెన్స్ నంబర్ రుజువు ఉంచండి; 30 రోజుల్లో పరిష్కారం కాకపోతే అంబుడ్స్‌మన్ అర్హత వస్తుంది.",
            ),
            EscalationStep(
                step_number=2,
                stage="IRDAI బీమా భరోసా (IGMS)",
                title="పరిష్కారం కాని ఫిర్యాదును IRDAI బీమా భరోసాలో నమోదు చేయండి",
                description="15 రోజుల్లో బీమా సంస్థ స్పందించకపోతే లేదా అసంతృప్తికర సమాధానం ఇస్తే, IRDAI బీమా భరోసా పోర్టల్‌లో ఫిర్యాదు చేయండి.",
                timeline="GROకు పంపిన 15 రోజుల తర్వాత లేదా అసంతృప్తికర సమాధానం వచ్చిన వెంటనే నమోదు చేయండి.",
                official_channel="https://bimabharosa.irdai.gov.in | టోల్-ఫ్రీ: 155255 లేదా 1800 4254 732 | complaints@irdai.gov.in",
                eligibility_and_limits="ఉచిత ప్రభుత్వ పోర్టల్; IRDAI పరిష్కారానికి సహకరిస్తుంది కానీ ఆర్థిక తీర్పులు ఇవ్వదు.",
                required_documents=[
                    "GRO ఫిర్యాదు రిఫరెన్స్ నంబర్ మరియు సమర్పణ రుజువు",
                    "GRO సమాధాన నకలు (అందినట్లయితే)",
                    "పాలసీ మరియు తిరస్కరణ లేఖ నకళ్లు",
                ],
                attention_flag=None,
            ),
            EscalationStep(
                step_number=3,
                stage="బీమా అంబుడ్స్‌మన్ (Insurance Ombudsman)",
                title="సంబంధిత బీమా అంబుడ్స్‌మన్‌కు ఫిర్యాదు చేయండి",
                description="30 రోజుల తర్వాత కూడా పరిష్కారం కాకపోతే లేదా తుది సమాధానంపై అసంతృప్తి ఉంటే, బీమా అంబుడ్స్‌మన్ వద్ద ఉచితంగా ఫిర్యాదు చేయండి.",
                timeline="తుది తిరస్కరణ తేదీ నుండి 1 సంవత్సరం లోపు తప్పనిసరిగా దాఖలు చేయాలి.",
                official_channel="Council for Insurance Ombudsmen: https://www.cioins.co.in (Form VI-A / ఆన్‌లైన్ పోర్టల్)",
                eligibility_and_limits="₹50 లక్షల వరకు ఆర్థిక పరిమితి (క్లెయిమ్ + పరిహారం). వ్యక్తిగత పాలసీలకు వర్తిస్తుంది; కేసు ఏ కోర్టు లేదా వినియోగదారుల ఫోరమ్‌లో పెండింగ్‌లో ఉండకూడదు.",
                required_documents=[
                    "Form VI-A / అంబుడ్స్‌మన్ ఫిర్యాదు ఫారం",
                    "బీమా సంస్థకు చేసిన అప్పీల్ మరియు తుది సమాధానం నకలు (లేదా 30 రోజుల రుజువు)",
                    "పాలసీ, తిరస్కరణ లేఖ మరియు వైద్య/క్లెయిమ్ రికార్డులు",
                ],
                attention_flag="తుది తిరస్కరణ తేదీ నుండి ఖచ్చితమైన 1 సంవత్సరం గడువు.",
            ),
        ]
    else:
        base_docs = [
            "Signed appeal letter citing policy clauses and claim number",
            "Copy of the insurance policy schedule and policy wording",
            "Copy of the insurer's claim rejection / repudiation letter",
            "All hospital/repair bills, discharge summary, and diagnostic reports (as applicable)",
        ]
        if missing:
            base_docs.extend([f"Additional evidence to address gap: {m}" for m in missing[:4]])
        steps = [
            EscalationStep(
                step_number=1,
                stage="Insurer Internal Grievance (GRO)",
                title="Submit Written Appeal to the Insurer's Grievance Redressal Officer",
                description=(
                    "Send your evidence-backed appeal letter and supporting documents to the insurer's "
                    "Grievance Redressal Officer (GRO) via their official grievance email or portal, and retain the acknowledgment number."
                ),
                timeline="Insurer must acknowledge within 3 working days and resolve within 15 days (IRDAI Protection of Policyholders' Interests Regulations).",
                official_channel="Insurer's designated Grievance Redressal Officer (GRO) email / branch / online portal",
                eligibility_and_limits="Available for all policyholders as the mandatory first escalation step before approaching IRDAI or the Ombudsman.",
                required_documents=base_docs,
                attention_flag="Keep proof of submission date and complaint reference number; 30 days of non-resolution unlocks Ombudsman eligibility.",
            ),
            EscalationStep(
                step_number=2,
                stage="IRDAI Bima Bharosa (IGMS)",
                title="Escalate Unresolved Complaint to IRDAI Bima Bharosa",
                description=(
                    "If the insurer does not respond within 15 days or provides an unsatisfactory reply, "
                    "register your complaint on IRDAI's Integrated Grievance Management System (Bima Bharosa)."
                ),
                timeline="File after 15 days of GRO submission without resolution, or immediately upon unsatisfactory GRO reply.",
                official_channel="https://bimabharosa.irdai.gov.in | Toll-free: 155255 or 1800 4254 732 | complaints@irdai.gov.in",
                eligibility_and_limits="Free government portal for tracking insurer compliance; IRDAI facilitates resolution but does not adjudicate monetary awards.",
                required_documents=[
                    "GRO complaint reference number and submission proof",
                    "Copy of GRO response (if received)",
                    "Policy & rejection letter copies",
                ],
                attention_flag=None,
            ),
            EscalationStep(
                step_number=3,
                stage="Insurance Ombudsman",
                title="File Complaint with the Jurisdictional Insurance Ombudsman",
                description=(
                    "If your claim remains unresolved for 30 days after approaching the insurer, or you are "
                    "dissatisfied with the final GRO decision, file a free complaint with the Insurance Ombudsman."
                ),
                timeline="Must be filed within 1 year from the date of the insurer's final rejection/order.",
                official_channel="Council for Insurance Ombudsmen: https://www.cioins.co.in (Form VI-A / online portal)",
                eligibility_and_limits=(
                    "Pecuniary jurisdiction up to Rs. 50 lakh (including claim + compensation). "
                    "Applies to individual/personal lines policies; matter must not be pending before any court, consumer forum, or arbitrator."
                ),
                required_documents=[
                    "Form VI-A / Ombudsman complaint form",
                    "Copy of representation to insurer and insurer's final reply (or proof 30 days elapsed)",
                    "Policy copy, rejection letter, and supporting medical/claim records",
                ],
                attention_flag="Strict 1-year limitation period from final rejection date.",
            ),
        ]

    return EscalationChecklistOut(
        case_id=case.case_id,
        insurance_type=case.insurance_type,
        insurer_name=case.insurer_name,
        steps=steps,
    )
