"""Arabic household sheet: the plan a family can actually follow."""
from __future__ import annotations


def arabic_sheet(plan: dict) -> str:
    lines = [
        "ورقة خطة التحويل — SarfWazn (صرف ووزن)",
        f"الممر: {plan.get('corridor','')} | لقطة الأسعار: {plan.get('period','')}",
        f"إجمالي الحاجة: ${plan.get('total_need',0):,.0f} | "
        f"كلفة الخطة: ${plan.get('sarfwazn_total',0):,.2f} "
        f"({plan.get('sarfwazn_pct',0)}٪ شاملة كلفة التوقيت)",
        f"الإرسال الشهري بأرخص مزوّد: ${plan.get('monthly_cheapest_total',0):,.2f} | "
        f"التوفير: ${plan.get('saving_vs_monthly',0):,.2f}",
        f"القيود: {plan.get('constraints','')}",
        "",
        "الإرسالات المخططة:",
    ]
    for s in plan.get("sends", []):
        months = "+".join(str(m + 1) for m in s["covers_months"])
        timing = "مقدّمًا (الأسرة تحتفظ بالفرق)" if s["timing"] == "advance" \
            else "مؤخرًا (الأسرة تنتظر)"
        lines.append(
            f"- الشهر {s['send_month']+1}: أرسل ${s['amount']:,.0f} عبر "
            f"{s['firm']} ({s['pickup_method']}) لتغطية الأشهر {months} — "
            f"الكلفة ${s['cost']:,.2f} ({s['cost_pct']}٪)، {timing}.")
    lines += [
        "",
        "تنبيه صادق: الأسعار من لقطة منشورة (البنك الدولي RPW) وليست عرضًا حيًا؛",
        "تحقق من السعر عند الإرسال. هذه أداة تخطيط فقط ولا تمسك مالًا ولا تحوّله.",
    ]
    return "\n".join(lines)
