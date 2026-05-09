from collections import Counter
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.schemas import AchievementBadge
from db.models import FoodItem, MealHistory, RecommendationLog


def _load_history_rows(db: Session, user_id: int, limit: int = 120):
    return db.execute(
        select(MealHistory, FoodItem)
        .join(FoodItem, MealHistory.food_id == FoodItem.id)
        .where(MealHistory.user_id == user_id)
        .where(MealHistory.accepted == 1)
        .order_by(MealHistory.meal_datetime.desc())
        .limit(limit)
    ).all()


def _load_log_rows(db: Session, user_id: int, limit: int = 120):
    return db.scalars(
        select(RecommendationLog)
        .where(RecommendationLog.user_id == user_id)
        .order_by(RecommendationLog.created_at.desc())
        .limit(limit)
    ).all()


def _has_three_hot_days(history_rows) -> bool:
    hot_days = []
    seen_dates = set()
    for meal, food in history_rows:
        meal_day = meal.meal_datetime.date()
        if meal_day in seen_dates:
            continue
        seen_dates.add(meal_day)
        if int(food.is_hot_food or 0) == 1:
            hot_days.append(meal_day)
        else:
            break
        if len(hot_days) >= 3:
            return True
    return False


def _has_two_recent_rejections(log_rows) -> bool:
    streak = 0
    for log in log_rows:
        if log.accepted == 0 and int(log.feedback_rating or 0) == 1:
            streak += 1
        else:
            break
        if streak >= 2:
            return True
    return False


def _weekly_top_category(history_rows):
    week_ago = datetime.now() - timedelta(days=7)
    recent = [food.category for meal, food in history_rows if meal.meal_datetime >= week_ago and food.category]
    if not recent:
        return None, 0
    category, count = Counter(recent).most_common(1)[0]
    return str(category), int(count)


def _has_budget_master(history_rows) -> bool:
    latest_five = history_rows[:5]
    if len(latest_five) < 5:
        return False
    return all(float(meal.price) < 20 for meal, _ in latest_five)


def _has_variety_explorer(history_rows) -> bool:
    latest_ten = history_rows[:10]
    if len(latest_ten) < 6:
        return False
    categories = {food.category for _, food in latest_ten if food.category}
    return len(categories) >= 5


def _has_quest_finisher(history_rows) -> bool:
    count = 0
    for meal, _ in history_rows[:20]:
        if not meal.mood_tag:
            continue
        if "玩家" in meal.mood_tag or "队员" in meal.mood_tag or "人类" in meal.mood_tag:
            count += 1
    return count >= 3


def _has_spice_survivor(history_rows) -> bool:
    latest = history_rows[:8]
    return sum(1 for _, food in latest if int(food.spicy_level or 0) >= 4) >= 3


def get_user_achievements(db: Session, user_id: int) -> list[AchievementBadge]:
    history_rows = _load_history_rows(db, user_id=user_id)
    log_rows = _load_log_rows(db, user_id=user_id)
    badges: list[AchievementBadge] = []

    if _has_three_hot_days(history_rows):
        badges.append(
            AchievementBadge(
                title="热乎派信徒",
                description="连续 3 个有记录的日子都选择了热食，胃比嘴先被安抚好了。",
                condition="连续 3 天吃热食",
                rarity="rare",
            )
        )

    if _has_two_recent_rejections(log_rows):
        badges.append(
            AchievementBadge(
                title="选择困难症晚期",
                description="最近连续 2 次把推荐打回重做，说明你和命运还在拉扯。",
                condition="连续 2 次拒绝当前推荐",
                rarity="common",
            )
        )

    top_category, count = _weekly_top_category(history_rows)
    if top_category == "米饭类" and count >= 3:
        badges.append(
            AchievementBadge(
                title="盖饭统治者",
                description="一周内最常吃的是米饭类，碳水政权已完成稳定统治。",
                condition="一周内最常吃米饭类",
                rarity="rare",
            )
        )

    if _has_budget_master(history_rows):
        badges.append(
            AchievementBadge(
                title="食堂理财大师",
                description="最近 5 次都把预算压在 20 元以下，省钱与干饭并驾齐驱。",
                condition="连续 5 次价格低于 20 元",
                rarity="epic",
            )
        )

    if _has_variety_explorer(history_rows):
        badges.append(
            AchievementBadge(
                title="菜单地图探险家",
                description="最近 10 次里探索了至少 5 个类别，你的味蕾拒绝在舒适区买房。",
                condition="最近 10 次覆盖 5 个以上类别",
                rarity="rare",
            )
        )

    if _has_quest_finisher(history_rows):
        badges.append(
            AchievementBadge(
                title="支线任务执行官",
                description="你不只是吃饭，你是在认真推进干饭世界观。",
                condition="至少 3 次接受带情绪称号的推荐",
                rarity="epic",
            )
        )

    if _has_spice_survivor(history_rows):
        badges.append(
            AchievementBadge(
                title="胃部火山观察员",
                description="最近高辣出现频率偏高，系统向你的胃投去敬佩但担忧的目光。",
                condition="最近 8 次里至少 3 次高辣",
                rarity="rare",
            )
        )

    if not badges and history_rows:
        badges.append(
            AchievementBadge(
                title="认真干饭练习生",
                description="系统已经记住你在认真喂养自己，更多称号很快就会解锁。",
                condition="已有历史记录但尚未触发特殊成就",
                rarity="common",
            )
        )

    return badges
