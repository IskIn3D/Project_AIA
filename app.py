import streamlit as st

from agent.agent import load_system_prompt, run_agent


st.set_page_config(
    page_title="Поддержка интернет-магазина",
    page_icon="🎓",
    layout="centered"
)


def initialize_session():
    if "history" not in st.session_state:
        st.session_state.history = [
            {
                "role": "system",
                "content": load_system_prompt()
            }
        ]

    if "messages" not in st.session_state:
        st.session_state.messages = []

    if "pending_refund" not in st.session_state:
        st.session_state.pending_refund = {}


def reset_session():
    st.session_state.history = [
        {
            "role": "system",
            "content": load_system_prompt()
        }
    ]
    st.session_state.messages = []
    st.session_state.pending_refund = {}


initialize_session()


st.title("🎓 Поддержка интернет-магазина")
st.caption("ИИ-агент поддержки покупателей онлайн-курсов")

with st.sidebar:
    st.subheader("Управление чатом")

    if st.button("Очистить диалог", use_container_width=True):
        reset_session()
        st.rerun()

    st.divider()

    st.caption("Агент помогает:")
    st.markdown(
        """
        - Находить заказы
        - Проверять возможность возврата
        - Оформлять возвраты
        - Получать информацию о курсах
        - Проверять условия выдачи сертификатов
        """
    )


for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])


user_text = st.chat_input("Введите сообщение...")


if user_text:
    st.session_state.messages.append({
        "role": "user",
        "content": user_text
    })

    with st.chat_message("user"):
        st.markdown(user_text)

    # Запускаем агента
    with st.chat_message("assistant"):
        with st.spinner("Агент обрабатывает запрос..."):
            try:
                answer = run_agent(
                    user_text,
                    st.session_state.history,
                    pending_refund=st.session_state.pending_refund
                )

                st.markdown(answer)

                st.session_state.messages.append({
                    "role": "assistant",
                    "content": answer
                })

            except Exception as error:
                st.error(
                    f"Ошибка при обработке запроса: {error}"
                )
