import asyncio
import logging
import os
from datetime import datetime, timedelta

# MAX API specific imports (adjust based on specific SDK docs)
from maxbot import Bot, Dispatcher, Message, CallbackQuery
from maxbot.keyboard import Keyboard, Button

from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy import Column, Integer, String, DateTime, select

# --- Настройки ---
TOKEN = os.getenv("MAX_BOT_TOKEN")
ADMIN_IDS = [os.getenv("ADMIN_ID"), "5127204058"] 
DATABASE_URL = os.getenv("DATABASE_URL")

Base = declarative_base()
engine = create_async_engine(DATABASE_URL)
async_session = sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

# --- FSM Replacement (In-Memory) ---
user_states = {}
user_data = {}

class OrderStates:
    choosing_service = "choosing_service"
    choosing_date = "choosing_date"
    choosing_time = "choosing_time"
    filling_form = "filling_form"
    input_step = "input_step"

# --- Модель БД ---
class AppointmentModel(Base):
    __tablename__ = "appointments"
    id = Column(Integer, primary_key=True)
    user_id = Column(String) # Changed to String for MAX platform safety
    username = Column(String)
    service = Column(String)
    date_val = Column(String) 
    time_val = Column(String) 
    pet_kind = Column(String)
    pet_name = Column(String)
    client_name = Column(String) 
    reason = Column(String)
    phone = Column(String)
    status = Column(String, default="pending")
    created_at = Column(DateTime, default=datetime.utcnow)

SERVICES_DATA = {
    "Анализы": "Биохимический анализ крови — 2500 ₽",
    "Приём": "Осмотр и консультация — 400 ₽",
    "Вакцинация": "Российские вакцины — от 1000 ₽",
    "Стоматология": "Чистка камня — от 3000 ₽",
    "Хирургия": "Кастрация (кот 1500₽ / кошка 2500₽)",
    "Чипирование": "С внесением в базу — 1500 ₽"
}

# --- Клавиатуры MAX ---
def main_menu_kb():
    kb = Keyboard()
    kb.add_row(Button(text="📅 Записаться на прием"), Button(text="💰 Услуги и цены"))
    kb.add_row(Button(text="📍 Контакты"), Button(text="🏥 О клинике"))
    return kb

def services_kb():
    kb = Keyboard(inline=True)
    for s in SERVICES_DATA.keys():
        kb.add_row(Button(text=s, payload=f"srv_{s}"))
    return kb

def dates_kb():
    kb = Keyboard(inline=True)
    count, days_to_check = 0, 1
    row = []
    while count < 6:
        date = datetime.now() + timedelta(days=days_to_check)
        if date.weekday() != 6:
            d_str = date.strftime("%d.%m")
            row.append(Button(text=d_str, payload=f"date_{d_str}_{date.weekday()}"))
            if len(row) == 3:
                kb.add_row(*row)
                row = []
            count += 1
        days_to_check += 1
    if row: kb.add_row(*row)
    return kb

async def times_kb(weekday, date_str):
    kb = Keyboard(inline=True)
    weekday = int(weekday)
    all_slots = ["10:00", "11:00"] if weekday == 5 else ["10:00", "11:00", "13:00", "14:00", "15:00", "16:00"]
    
    async with async_session() as session:
        res = await session.execute(select(AppointmentModel.time_val).where(
            AppointmentModel.date_val == date_str, AppointmentModel.status == "confirmed"))
        occupied = [r[0] for r in res.all()]
        
    row = []
    for slot in all_slots:
        btn_text = "❌ Занято" if slot in occupied else slot
        btn_payload = "none" if slot in occupied else f"time_{slot}"
        row.append(Button(text=btn_text, payload=btn_payload))
        if len(row) == 4:
            kb.add_row(*row)
            row = []
    if row: kb.add_row(*row)
    return kb

def form_kb(data):
    kb = Keyboard(inline=True)
    kind_val = data.get('pet_kind') or "📝 ввести..."
    name_val = data.get('pet_name') or "📝 ввести..."
    phone_val = data.get('phone') or "📝 ввести..."
    client_val = data.get('client_name') or "📝 ввести..."
    reason_val = data.get('reason') or "📝 ввести..."

    kb.add_row(Button(text=f"🐾 Животное и возраст: {kind_val}", payload="field_pet_kind"))
    kb.add_row(Button(text=f"🏷 Кличка питомца: {name_val}", payload="field_pet_name"))
    kb.add_row(Button(text=f"📞 Контактный телефон: {phone_val}", payload="field_phone"))
    kb.add_row(Button(text=f"👤 Как к Вам обращаться: {client_val}", payload="field_client_name"))
    kb.add_row(Button(text=f"❓ Причина обращения: {reason_val}", payload="field_reason"))
    
    if all([data.get('pet_kind'), data.get('pet_name'), data.get('phone'), data.get('client_name'), data.get('reason')]):
        kb.add_row(Button(text="🚀 ОТПРАВИТЬ ЗАПИСЬ", payload="submit_form"))
    return kb

bot = Bot(token=TOKEN)
dp = Dispatcher(bot)

# --- Хендлеры ---
@dp.on_message(text="/start")
async def cmd_start(msg: Message):
    await msg.reply("Здравствуйте! Ветеринарный кабинет приветствует вас.", keyboard=main_menu_kb())

@dp.on_message(text="💰 Услуги и цены")
async def show_prices(msg: Message):
    text = "<b>Наши услуги:</b>\n\n" + "\n".join([f"• <b>{k}</b>: {v}" for k,v in SERVICES_DATA.items()])
    await msg.reply(text)

@dp.on_message(text="📍 Контакты")
async def show_contacts(msg: Message):
    await msg.reply("📍 Анапа, ул. Маяковского, 169\n📞 +7 (918) 462-08-75\n⏰ ПН-ПТ 10-17, СБ 10-13")

@dp.on_message(text="🏥 О клинике")
async def about(msg: Message):
    await msg.reply("Ветеринарный кабинет: профессиональный уход, анализы за 30 мин, хирургия, стоматология и вакцинация.")

@dp.on_message(text="📅 Записаться на прием")
async def start_app(msg: Message):
    user_id = str(msg.from_user.id)
    user_states[user_id] = OrderStates.choosing_service
    user_data[user_id] = {}
    await msg.reply("Выберите услугу:", keyboard=services_kb())

@dp.on_callback(payload_prefix="srv_")
async def srv_ok(cb: CallbackQuery):
    user_id = str(cb.from_user.id)
    service = cb.payload.split("_")[1]
    
    user_data.setdefault(user_id, {})["chosen_service"] = service
    user_states[user_id] = OrderStates.choosing_date
    
    await cb.edit_message(f"Услуга: {service}. Выберите дату:", keyboard=dates_kb())

@dp.on_callback(payload_prefix="date_")
async def date_ok(cb: CallbackQuery):
    user_id = str(cb.from_user.id)
    _, d_str, wd = cb.payload.split("_")
    
    user_data[user_id]["chosen_date"] = d_str
    user_data[user_id]["weekday"] = wd
    user_states[user_id] = OrderStates.choosing_time
    
    kb = await times_kb(wd, d_str)
    await cb.edit_message(f"Дата: {d_str}. Время:", keyboard=kb)

@dp.on_callback(payload_prefix="time_")
async def time_selected(cb: CallbackQuery):
    user_id = str(cb.from_user.id)
    t_slot = cb.payload.split("_")[1]
    user_data[user_id]["chosen_time"] = t_slot
    
    service = user_data[user_id].get('chosen_service', 'Не выбрана')
    user_states[user_id] = OrderStates.filling_form
    
    await cb.edit_message(
        f"🩺 Услуга: {service}\n📝 АНКЕТА ЗАПИСИ\nЗаполните поля ниже:",
        keyboard=form_kb(user_data[user_id])
    )

@dp.on_callback(payload_prefix="field_")
async def field_click(cb: CallbackQuery):
    user_id = str(cb.from_user.id)
    field = cb.payload.replace("field_", "")
    
    user_data[user_id]["current_editing"] = field
    user_states[user_id] = OrderStates.input_step
    
    prompts = {
        "pet_kind": "Введите вид животного и возраст:",
        "pet_name": "Введите кличку питомца:",
        "phone": "Введите ваш номер телефона:",
        "client_name": "Как к Вам обращаться (Ваше имя):",
        "reason": "Опишите причину обращения:"
    }
    await bot.send_message(user_id, prompts[field])

# Generic message handler catching text input based on FSM state
@dp.on_message()
async def input_received(msg: Message):
    user_id = str(msg.from_user.id)
    state = user_states.get(user_id)
    
    if state == OrderStates.input_step:
        field = user_data[user_id].get('current_editing')
        user_data[user_id][field] = msg.text
        user_states[user_id] = OrderStates.filling_form
        
        await msg.reply("Данные внесены в бланк.", keyboard=form_kb(user_data[user_id]))

@dp.on_callback(payload="submit_form")
async def form_submit(cb: CallbackQuery):
    user_id = str(cb.from_user.id)
    data = user_data.get(user_id, {})
    
    async with async_session() as session:
        new_app = AppointmentModel(
            user_id=user_id, 
            username=cb.from_user.username,
            service=data.get('chosen_service'), 
            date_val=data.get('chosen_date'),
            time_val=data.get('chosen_time'), 
            pet_kind=data.get('pet_kind'),
            pet_name=data.get('pet_name'), 
            client_name=data.get('client_name'),
            reason=data.get('reason'), 
            phone=data.get('phone')
        )
        session.add(new_app)
        await session.flush()
        app_id = new_app.id
        await session.commit()

    await cb.edit_message(f"✅ Заявка №{app_id} отправлена администратору!")
    
    admin_msg = (
        f"🔔 ЗАЯВКА №{app_id}\n🕒 {data.get('chosen_date')} в {data.get('chosen_time')}\n"
        f"🩺 Услуга: {data.get('chosen_service')}\n---------------------------\n"
        f"👤 Клиент: {data.get('client_name')}\n📞 Тел: {data.get('phone')}\n"
        f"🐾 Питомец: {data.get('pet_kind')} ({data.get('pet_name')})\n💬 Причина: {data.get('reason')}"
    )
    
    adm_kb = Keyboard(inline=True)
    adm_kb.add_row(Button(text="✅ Подтвердить", payload=f"adm_ok_{app_id}"))
    
    for a_id in ADMIN_IDS:
        try:
            await bot.send_message(a_id, admin_msg, keyboard=adm_kb)
        except Exception as e:
            logging.error(f"Failed to send admin msg: {e}")
            
    # Clear state
    user_states.pop(user_id, None)
    user_data.pop(user_id, None)

@dp.on_callback(payload_prefix="adm_ok_")
async def adm_ok(cb: CallbackQuery):
    app_id = int(cb.payload.split("_")[2])
    async with async_session() as session:
        app = await session.get(AppointmentModel, app_id)
        if app:
            app.status = "confirmed"
            await session.commit()
            await bot.send_message(app.user_id, f"✅ Ваша запись на {app.time_val} ({app.date_val}) подтверждена!")
            await cb.edit_message("✅ ПОДТВЕРЖДЕНО")

async def main():
    logging.basicConfig(level=logging.INFO)
    async with engine.begin() as conn: 
        await conn.run_sync(Base.metadata.create_all)
    await dp.start_polling()

if __name__ == "__main__":
    asyncio.run(main())