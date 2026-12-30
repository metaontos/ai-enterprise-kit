# Сессия
1. ./ekit validate. Получи ./ekit snapshot либо начни с шаблона enterprise.json внутри навыка. Замени учебные данные и укажи state из ekit.yaml.
2. Сохрани полный кандидат в strategy/candidate.json, не поверх снимка. ./ekit propose strategy/candidate.json, затем ./ekit review C-ID. Покажи все удаления, основания и риски.
3. Владелец выполняет ./ekit approve C-ID --owner Имя --reason "Основание" либо reject с теми же параметрами. Затем ./ekit snapshot, ./ekit explore. Для истории ./ekit history PRD-01. Для вывода из эксплуатации ./ekit retire PRD-01; при зависимостях подготовь согласованный пакет изменений.
4. ./ekit import marketing --review. Проверь inbox/approvals/P-*.json. Для свидетельства ./ekit evidence P-ID KPRD-01 supports либо contradicts. Это новая заявка, не факт принятия гипотезы. Для предложения сформируй вопрос и варианты в следующем кандидате. Устаревшие предложения пересмотри прежде, чем переносить в модель.
