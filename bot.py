"""
Fiat Ducato 250/250FL Expert Bot
Aiogram 3.x | Python 3.11+
"""

import asyncio
import json
import logging
import os
import re
import time
from collections import defaultdict
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    BotCommand,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

# ─────────────────────────────────────────────
# КОНФИГУРАЦИЯ
# ─────────────────────────────────────────────
TOKEN = os.getenv("BOT_TOKEN", "YOUR_TOKEN_HERE")
KB_PATH = Path(__file__).parent / "knowledge_base.json"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("DucatoBot")

# ─────────────────────────────────────────────
# АНТИ-СПАМ (rate limiter)
# ─────────────────────────────────────────────
_spam_tracker: dict[int, list[float]] = defaultdict(list)
SPAM_MAX_MSGS = 8       # сообщений
SPAM_WINDOW_SEC = 10    # за N секунд


def is_spam(user_id: int) -> bool:
    now = time.time()
    history = _spam_tracker[user_id]
    history[:] = [t for t in history if now - t < SPAM_WINDOW_SEC]
    history.append(now)
    return len(history) > SPAM_MAX_MSGS


# ─────────────────────────────────────────────
# ЗАГРУЗКА БАЗЫ ЗНАНИЙ
# ─────────────────────────────────────────────
def load_kb() -> dict:
    with open(KB_PATH, encoding="utf-8") as f:
        return json.load(f)


KB = load_kb()


# ─────────────────────────────────────────────
# ФОРМАТТЕРЫ
# ─────────────────────────────────────────────
def fmt_maintenance_card(engine_key: str) -> str:
    m = KB["maintenance"][engine_key]
    oil = m["oil"]
    belt = m.get("timing_belt") or m.get("timing_chain")
    belt_type = "🔗 Цепной ГРМ" if "timing_chain" in m else "⚙️ Ременной ГРМ"

    lines = [
        f"🚗 <b>Двигатель {engine_key.replace('_', ' ').upper()}</b>",
        f"<i>{m['engine_code']}</i>",
        "",
        "🛢 <b>МАСЛО ДВИГАТЕЛЯ</b>",
        f"• Спецификация: <code>{oil['spec']}</code>",
        f"• Объём (без фильтра): <b>{oil['capacity_liters']} л</b>",
        f"• Объём (с фильтром): <b>{oil['with_filter_liters']} л</b>",
        f"• Момент затяжки пробки: <b>{oil['drain_plug_torque_nm']} Нм</b>",
        f"• Интервал замены: <b>{oil['change_interval_km']:,} км / {oil['change_interval_months']} мес.</b>",
        f"• Фильтр: <code>{oil['filter_article']}</code>",
        "",
        "✅ <b>РЕКОМЕНДОВАННЫЕ МАСЛА:</b>",
    ]
    for rec in oil["recommended"]:
        lines.append(f"  — {rec}")

    lines += [""]
    flt = m["filters"]
    lines += [
        "🔧 <b>ФИЛЬТРЫ</b>",
        f"• Воздушный: <code>{flt['air']['article_oem']}</code> / Mann <code>{flt['air']['article_mann']}</code>",
        f"  замена каждые {flt['air']['change_km']:,} км",
        f"• Топливный: <code>{flt['fuel']['article_oem']}</code> / Mann <code>{flt['fuel']['article_mann']}</code>",
        f"  замена каждые {flt['fuel']['change_km']:,} км",
        f"• Салонный: Mann <code>{flt['cabin']['article_mann']}</code>",
        f"  замена каждые {flt['cabin']['change_km']:,} км",
        "",
        f"{belt_type}",
    ]
    if "timing_belt" in m:
        b = m["timing_belt"]
        lines += [
            f"• Интервал: <b>{b['interval_km']:,} км / {b['interval_months']} мес.</b>",
            f"• Комплект: <code>{b['kit_article_oem']}</code>",
            f"• Включает: {', '.join(b['kit_includes'])}",
            "• Моменты затяжки:",
            f"  — Шестерня распредвала: <b>{b['torques']['camshaft_sprocket_nm']} Нм</b>",
            f"  — Шестерня коленвала: <b>{b['torques']['crankshaft_sprocket_nm']} Нм</b>",
            f"  — Натяжитель: <b>{b['torques']['tensioner_nm']} Нм</b>",
            f"  — Помпа: <b>{b['torques']['water_pump_nm']} Нм</b>",
            f"⚠️ <b>{b['warning']}</b>",
        ]
    else:
        tc = m["timing_chain"]
        lines += [
            f"• <b>{tc['warning']}</b>",
            f"• Диагностика: {tc['stretching_diagnosis']}",
        ]

    cool = m["coolant"]
    lines += [
        "",
        "🌡 <b>ОХЛАЖДЕНИЕ</b>",
        f"• ОЖ: <code>{cool['spec']}</code>",
        f"• Объём: <b>{cool['capacity_liters']} л</b>",
        f"• Замена: каждые <b>{cool['change_years']} лет</b>",
        f"• Артикул: <code>{cool['article_oem']}</code>",
        f"• Термостат открывается при: <b>{cool['thermostat_temp_c']}°С</b>",
    ]

    gp = m.get("glow_plugs")
    if gp:
        lines += [
            "",
            "🔌 <b>СВЕЧИ НАКАЛИВАНИЯ</b>",
            f"• Артикул: <code>{gp['article_oem']}</code>",
            f"• Количество: <b>{gp['qty']} шт.</b>",
            f"• Момент затяжки: <b>{gp['torque_nm']} Нм</b>",
            f"• Сопротивление: <b>{gp['resistance_ohm']} Ом</b>",
        ]

    return "\n".join(lines)


def fmt_problem_card(prob: dict) -> str:
    urgency_icons = {"средняя": "🟡", "высокая": "🔴", "КРИТИЧЕСКАЯ — остановить двигатель!": "🆘"}

    lines = [
        f"🔧 <b>{prob['title']}</b>",
        "",
        "📍 <b>СИМПТОМЫ:</b>",
    ]
    for s in prob["symptoms"]:
        lines.append(f"  • {s}")

    lines += [
        "",
        "❓ <b>ПРИЧИНА:</b>",
        prob["cause"],
        "",
        "✅ <b>РЕШЕНИЕ:</b>",
    ]
    for step in prob["solution"]:
        lines.append(f"  {step}")

    lines += ["", "🔩 <b>ЗАПЧАСТИ / АРТИКУЛЫ:</b>"]
    for p in prob["parts"]:
        qty = f" × {p['qty']}" if "qty" in p else ""
        lines.append(f"  • {p['name']}: <code>{p['article']}</code>{qty}")

    lines += [
        "",
        f"💶 <b>Стоимость ремонта:</b> {prob['cost_estimate_eur']}",
    ]
    return "\n".join(lines)


def fmt_error_card(err: dict) -> str:
    urgency_map = {
        "средняя": "🟡 Средняя",
        "высокая": "🔴 Высокая",
        "КРИТИЧЕСКАЯ — остановить двигатель!": "🆘 КРИТИЧЕСКАЯ — ЗАГЛУШИТЬ ДВИГАТЕЛЬ!",
    }
    urgency = urgency_map.get(err["urgency"], err["urgency"])

    lines = [
        f"⚡ <b>Код ошибки: {err['code']}</b>",
        f"📂 Система: <i>{err['system']}</i>",
        f"📌 {err['title']}",
        "",
        f"📖 <b>ОПИСАНИЕ:</b>",
        err["description"],
        "",
        "❓ <b>ВОЗМОЖНЫЕ ПРИЧИНЫ:</b>",
    ]
    for c in err["causes"]:
        lines.append(f"  • {c}")

    lines += [
        "",
        "✅ <b>РЕШЕНИЕ:</b>",
        err["solution"],
        "",
        "🔩 <b>ЗАПЧАСТИ:</b>",
    ]
    for p in err["parts"]:
        lines.append(f"  • {p['name']}: <code>{p['article']}</code>")

    lines += ["", f"⚠️ <b>Срочность:</b> {urgency}"]
    return "\n".join(lines)


def fmt_fuse_block(block_key: str) -> str:
    block = KB["fuses"][block_key]
    lines = [
        f"🔌 <b>{block['location']}</b>",
        "",
    ]
    for f in block["fuses"]:
        lines.append(f"<code>{f['pos']:4}</code> | <b>{f['amp']:3}A</b> | {f['desc']}")
    return "\n".join(lines)


def fmt_quick_ref() -> str:
    qr = KB["quick_reference"]
    adb = qr["adblue"]
    bat = qr["battery"]
    tp = qr["tire_pressure_bar"]

    return (
        "📋 <b>БЫСТРЫЙ СПРАВОЧНИК</b>\n"
        "\n"
        "🔩 <b>Колёса</b>\n"
        f"  • Момент затяжки болтов: <b>{qr['wheel_torque_nm']} Нм</b>\n"
        f"  • Давление перед (норм.): <b>{tp['front']} бар</b>\n"
        f"  • Давление сзади (пусто): <b>{tp['rear_empty']} бар</b>\n"
        f"  • Давление сзади (груз): <b>{tp['rear_loaded']} бар</b>\n"
        f"  ℹ️ {tp['note']}\n"
        "\n"
        "🔋 <b>АКБ</b>\n"
        f"  • Ёмкость: <b>{bat['capacity_ah']} Ач</b>\n"
        f"  • ПТ: <b>{bat['cold_crank_amp']} A (EN)</b>\n"
        f"  ⚠️ {bat['replacement_note']}\n"
        "\n"
        "💧 <b>AdBlue</b>\n"
        f"  • Объём бака: <b>{adb['tank_liters']} л</b>\n"
        f"  • Расход: {adb['consumption_per_1000km']} / 1000 км\n"
        f"  • Предупреждение: за <b>{adb['warning_km_left']} км</b>\n"
        f"  • Стоп: за <b>{adb['shutdown_warning_km']} км</b>\n"
        f"  🚨 {adb['note']}\n"
        "\n"
        "🚛 <b>Буксировка</b>\n"
        f"  • Прицеп с тормозами: <b>{qr['towing']['max_trailer_braked_kg']} кг</b>\n"
        f"  • Прицеп без тормозов: <b>{qr['towing']['max_trailer_unbraked_kg']} кг</b>\n"
        f"  • Нагрузка на шарок: <b>{qr['towing']['tongue_weight_kg']} кг</b>"
    )


# ─────────────────────────────────────────────
# УМНЫЙ ПОИСК
# ─────────────────────────────────────────────
def smart_search(query: str) -> str | None:
    q = query.strip().upper()

    # 1. Прямой поиск кода ошибки (P0xxx)
    error_match = re.fullmatch(r"P\d{4}", q)
    if error_match:
        for err in KB["error_codes"]:
            if err["code"] == q:
                return fmt_error_card(err)
        return f"❌ Код <b>{q}</b> не найден в базе.\n\nПроверьте код в документации Fiat EOBD или задайте вопрос сообществу."

    # 2. Поиск по ключевым словам в болячках
    ql = query.lower()
    for prob in KB["common_problems"]:
        if any(kw in ql for kw in prob.get("keywords", [])):
            return fmt_problem_card(prob)

    # 3. Поиск по ключевым словам в кодах ошибок
    for err in KB["error_codes"]:
        title_low = err["title"].lower()
        desc_low = err["description"].lower()
        if ql in title_low or ql in desc_low or any(ql in c.lower() for c in err["causes"]):
            return fmt_error_card(err)

    # 4. Поиск по ТО
    to_kw = {
        "гтм": "2.3_F1A", "грм": "2.3_F1A", "ремень": "2.3_F1A",
        "цепь": "3.0_F1C", "масло": "2.3_F1A", "фильтр": "2.3_F1A",
        "2.3": "2.3_F1A", "f1a": "2.3_F1A",
        "3.0": "3.0_F1C", "f1c": "3.0_F1C",
    }
    for kw, engine_key in to_kw.items():
        if kw in ql:
            return fmt_maintenance_card(engine_key)

    return None


# ─────────────────────────────────────────────
# КЛАВИАТУРЫ
# ─────────────────────────────────────────────
def kb_main() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🔧 Регламент ТО", callback_data="menu_to")
    builder.button(text="💉 База болячек", callback_data="menu_problems")
    builder.button(text="⚡ Коды ошибок", callback_data="menu_errors")
    builder.button(text="🔌 Предохранители", callback_data="menu_fuses")
    builder.button(text="📋 Быстрый справочник", callback_data="quick_ref")
    builder.button(text="🔍 Умный поиск", callback_data="search_hint")
    builder.adjust(2, 2, 1, 1)
    return builder.as_markup()


def kb_to() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="2.3 Multijet (F1A)", callback_data="to_2.3_F1A")
    builder.button(text="3.0 Multijet (F1C)", callback_data="to_3.0_F1C")
    builder.button(text="◀️ Главное меню", callback_data="menu_main")
    builder.adjust(1, 1, 1)
    return builder.as_markup()


def kb_problems() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for prob in KB["common_problems"]:
        builder.button(text=prob["title"][:45], callback_data=f"prob_{prob['id']}")
    builder.button(text="◀️ Главное меню", callback_data="menu_main")
    builder.adjust(1)
    return builder.as_markup()


def kb_errors() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for err in KB["error_codes"]:
        urgency_icon = {"средняя": "🟡", "высокая": "🔴"}.get(err["urgency"], "🆘")
        builder.button(
            text=f"{urgency_icon} {err['code']} — {err['system']}",
            callback_data=f"err_{err['code']}",
        )
    builder.button(text="◀️ Главное меню", callback_data="menu_main")
    builder.adjust(1)
    return builder.as_markup()


def kb_fuses() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🔌 Под капотом (Maxi)", callback_data="fuse_engine_bay")
    builder.button(text="📟 Торпедо", callback_data="fuse_dashboard")
    builder.button(text="🚛 Стойка B (грузовые)", callback_data="fuse_b_pillar")
    builder.button(text="◀️ Главное меню", callback_data="menu_main")
    builder.adjust(1)
    return builder.as_markup()


def kb_back(target: str = "menu_main") -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="◀️ Назад", callback_data=target)
    return builder.as_markup()


# ─────────────────────────────────────────────
# ИНИЦИАЛИЗАЦИЯ
# ─────────────────────────────────────────────
bot = Bot(token=TOKEN, parse_mode=ParseMode.HTML)
dp = Dispatcher()

WELCOME_TEXT = (
    "🚐 <b>Fiat Ducato 250/250FL — Экспертная база</b>\n"
    "\n"
    "Полная база знаний по техническому обслуживанию, диагностике и ремонту.\n"
    "\n"
    "📌 <b>Моторы в базе:</b> 2.3 Multijet (F1A) · 3.0 Multijet (F1C)\n"
    "📌 <b>Годы:</b> 2006–2023 (кузов 250 / 250FL)\n"
    "\n"
    "💡 <b>Умный поиск:</b> просто напишите код ошибки (<code>P0480</code>) "
    "или ключевое слово (<code>форсунка</code>, <code>ГРМ</code>, <code>термостат</code>)"
)

SEARCH_HINT = (
    "🔍 <b>Умный поиск</b>\n"
    "\n"
    "Просто напишите в чат:\n"
    "  • Код ошибки OBD: <code>P0480</code>, <code>P2002</code>, <code>P0087</code>\n"
    "  • Ключевое слово: <code>форсунка</code>, <code>термостат</code>, <code>ГРМ</code>\n"
    "  • Узел или система: <code>EGR</code>, <code>КПП</code>, <code>масса</code>, <code>DPF</code>\n"
    "\n"
    "Бот найдёт карточку из базы автоматически."
)


# ─────────────────────────────────────────────
# ХЭНДЛЕРЫ — СООБЩЕНИЯ
# ─────────────────────────────────────────────
@dp.message(CommandStart())
async def cmd_start(message: Message):
    if is_spam(message.from_user.id):
        return
    await message.answer(WELCOME_TEXT, reply_markup=kb_main())


@dp.message(Command("help"))
async def cmd_help(message: Message):
    if is_spam(message.from_user.id):
        return
    await message.answer(
        "📖 <b>Команды бота:</b>\n"
        "\n"
        "/start — главное меню\n"
        "/help — эта справка\n"
        "/search — подсказка по умному поиску\n"
        "\n"
        "Или просто напишите код ошибки / ключевое слово.",
        reply_markup=kb_back(),
    )


@dp.message(Command("search"))
async def cmd_search(message: Message):
    if is_spam(message.from_user.id):
        return
    await message.answer(SEARCH_HINT, reply_markup=kb_back())


@dp.message(F.text)
async def handle_text(message: Message):
    uid = message.from_user.id
    if is_spam(uid):
        logger.warning("SPAM blocked: user_id=%s", uid)
        await message.answer("⏱ Слишком много запросов. Подождите немного.")
        return

    text = message.text.strip()
    logger.info("Search query: user_id=%s query=%r", uid, text)

    result = smart_search(text)
    if result:
        await message.answer(result, reply_markup=kb_back())
    else:
        await message.answer(
            f"🔎 По запросу «<b>{text}</b>» ничего не найдено.\n\n"
            "Попробуйте:\n"
            "  • Код ошибки: <code>P0480</code>\n"
            "  • Ключевое слово: <code>термостат</code>, <code>форсунка</code>\n"
            "  • Или выберите раздел в меню:",
            reply_markup=kb_main(),
        )


# ─────────────────────────────────────────────
# ХЭНДЛЕРЫ — CALLBACK
# ─────────────────────────────────────────────
@dp.callback_query(F.data == "menu_main")
async def cb_main(cb: CallbackQuery):
    await cb.message.edit_text(WELCOME_TEXT, reply_markup=kb_main())
    await cb.answer()


@dp.callback_query(F.data == "menu_to")
async def cb_to_menu(cb: CallbackQuery):
    await cb.message.edit_text(
        "⚙️ <b>Регламент технического обслуживания</b>\n\nВыберите двигатель:",
        reply_markup=kb_to(),
    )
    await cb.answer()


@dp.callback_query(F.data.startswith("to_"))
async def cb_to_engine(cb: CallbackQuery):
    engine_key = cb.data.removeprefix("to_")
    try:
        text = fmt_maintenance_card(engine_key)
        builder = InlineKeyboardBuilder()
        builder.button(text="◀️ Выбор двигателя", callback_data="menu_to")
        builder.button(text="🏠 Главное меню", callback_data="menu_main")
        builder.adjust(2)
        await cb.message.edit_text(text, reply_markup=builder.as_markup())
    except KeyError:
        await cb.answer("Данные не найдены.", show_alert=True)
    await cb.answer()


@dp.callback_query(F.data == "menu_problems")
async def cb_problems_menu(cb: CallbackQuery):
    await cb.message.edit_text(
        "💉 <b>База типичных проблем Ducato 250/250FL</b>\n\nВыберите проблему:",
        reply_markup=kb_problems(),
    )
    await cb.answer()


@dp.callback_query(F.data.startswith("prob_"))
async def cb_problem(cb: CallbackQuery):
    prob_id = cb.data.removeprefix("prob_")
    prob = next((p for p in KB["common_problems"] if p["id"] == prob_id), None)
    if not prob:
        await cb.answer("Проблема не найдена.", show_alert=True)
        return
    builder = InlineKeyboardBuilder()
    builder.button(text="◀️ Список болячек", callback_data="menu_problems")
    builder.button(text="🏠 Главное меню", callback_data="menu_main")
    builder.adjust(2)
    await cb.message.edit_text(fmt_problem_card(prob), reply_markup=builder.as_markup())
    await cb.answer()


@dp.callback_query(F.data == "menu_errors")
async def cb_errors_menu(cb: CallbackQuery):
    await cb.message.edit_text(
        "⚡ <b>Коды ошибок OBD-II / EOBD</b>\n\n"
        "🟡 — средняя срочность\n"
        "🔴 — высокая срочность\n"
        "🆘 — критическая (немедленно остановить!)\n\n"
        "Или напишите код напрямую: <code>P0638</code>",
        reply_markup=kb_errors(),
    )
    await cb.answer()


@dp.callback_query(F.data.startswith("err_"))
async def cb_error(cb: CallbackQuery):
    code = cb.data.removeprefix("err_")
    err = next((e for e in KB["error_codes"] if e["code"] == code), None)
    if not err:
        await cb.answer("Код не найден.", show_alert=True)
        return
    builder = InlineKeyboardBuilder()
    builder.button(text="◀️ Список ошибок", callback_data="menu_errors")
    builder.button(text="🏠 Главное меню", callback_data="menu_main")
    builder.adjust(2)
    await cb.message.edit_text(fmt_error_card(err), reply_markup=builder.as_markup())
    await cb.answer()


@dp.callback_query(F.data == "menu_fuses")
async def cb_fuses_menu(cb: CallbackQuery):
    await cb.message.edit_text(
        "🔌 <b>Справочник предохранителей</b>\n\nВыберите блок:",
        reply_markup=kb_fuses(),
    )
    await cb.answer()


@dp.callback_query(F.data.startswith("fuse_"))
async def cb_fuse(cb: CallbackQuery):
    block_key = cb.data.removeprefix("fuse_")
    try:
        text = fmt_fuse_block(block_key)
    except KeyError:
        await cb.answer("Блок не найден.", show_alert=True)
        return
    builder = InlineKeyboardBuilder()
    builder.button(text="◀️ Блоки предохранителей", callback_data="menu_fuses")
    builder.button(text="🏠 Главное меню", callback_data="menu_main")
    builder.adjust(2)
    await cb.message.edit_text(text, reply_markup=builder.as_markup())
    await cb.answer()


@dp.callback_query(F.data == "quick_ref")
async def cb_quick_ref(cb: CallbackQuery):
    await cb.message.edit_text(fmt_quick_ref(), reply_markup=kb_back())
    await cb.answer()


@dp.callback_query(F.data == "search_hint")
async def cb_search_hint(cb: CallbackQuery):
    await cb.message.edit_text(SEARCH_HINT, reply_markup=kb_back())
    await cb.answer()


# ─────────────────────────────────────────────
# ЗАПУСК
# ─────────────────────────────────────────────
async def set_commands():
    await bot.set_my_commands([
        BotCommand(command="start", description="Главное меню"),
        BotCommand(command="help", description="Справка по боту"),
        BotCommand(command="search", description="Как использовать поиск"),
    ])


async def main():
    logger.info("Starting Ducato Expert Bot...")
    await set_commands()
    await dp.start_polling(bot, skip_updates=True)


if __name__ == "__main__":
    asyncio.run(main())
