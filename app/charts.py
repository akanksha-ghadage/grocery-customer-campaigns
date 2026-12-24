"""Chart styles shared by every page: one accent colour, thin marks, labels on the marks."""
import altair as alt

BLUE, GREY, INK, MUTED = "#257de0", "#b9bec4", "#191919", "#666666"
BAR = {"height": 18, "cornerRadiusEnd": 4}


def finish(chart, height):
    return (chart.properties(height=height).configure_view(stroke=None)
            .configure_axis(labelColor=MUTED, titleColor=MUTED, gridColor="#ececec", domain=False, ticks=False,
                            labelFontSize=12, titleFontSize=12, titleFontWeight="normal", labelLimit=220))


def bars(frame, name, value, text, title, highlight=None):
    """Horizontal bars, largest first, with the value written at the end of each bar."""
    base = alt.Chart(frame).encode(
        y=alt.Y(f"{name}:N", sort=None, title=None),
        x=alt.X(f"{value}:Q", title=title, axis=None, scale=alt.Scale(domainMin=0, padding=40)),
        tooltip=[alt.Tooltip(f"{name}:N", title=" "), alt.Tooltip(f"{text}:N", title=title)])
    colour = alt.value(BLUE) if highlight is None else alt.condition(
        alt.FieldOneOfPredicate(name, highlight), alt.value(BLUE), alt.value(GREY))
    marks = base.mark_bar(**BAR).encode(color=colour)
    labels = base.mark_text(align="left", dx=6, color=INK, fontSize=12).encode(text=f"{text}:N")
    return finish(marks + labels, 34 * len(frame) + 10)


def line(frame, time, value, title, time_format="%b", number_format="$,.0f"):
    base = alt.Chart(frame).encode(
        x=alt.X(f"{time}:T", title=None, axis=alt.Axis(format=time_format, grid=False, tickCount="month")),
        y=alt.Y(f"{value}:Q", title=title, axis=alt.Axis(format=number_format, tickCount=4), scale=alt.Scale(zero=True)))
    near = alt.selection_point(nearest=True, on="pointerover", fields=[time], empty=False)
    dots = base.mark_circle(size=90, color=BLUE).encode(
        opacity=alt.condition(near, alt.value(1), alt.value(0)),
        tooltip=[alt.Tooltip(f"{time}:T", title="Date", format="%B" if time_format == "%b" else "%d %b"),
                 alt.Tooltip(f"{value}:Q", title=title, format=number_format)]).add_params(near)
    return finish(base.mark_line(color=BLUE, strokeWidth=2) + dots, 260)


def ranges(frame, name, value, low, high, title):
    """A dot for the estimate and a line for its 95% range, against a zero line."""
    tips = [alt.Tooltip(f"{name}:N", title=" "), alt.Tooltip(f"{value}:Q", title="Gap", format="$.2f"),
            alt.Tooltip(f"{low}:Q", title="Low", format="$.2f"), alt.Tooltip(f"{high}:Q", title="High", format="$.2f")]
    base = alt.Chart(frame).encode(y=alt.Y(f"{name}:N", sort=None, title=None), tooltip=tips)
    span = base.mark_rule(strokeWidth=2, color=BLUE).encode(
        x=alt.X(f"{low}:Q", title=title, axis=alt.Axis(format="$.0f", tickCount=6)), x2=f"{high}:Q")
    dot = base.mark_circle(size=110, color=BLUE, opacity=1).encode(x=f"{value}:Q")
    label = base.mark_text(dy=-14, color=INK, fontSize=12).encode(x=f"{value}:Q", text=alt.Text(f"{value}:Q", format="$.2f"))
    zero = alt.Chart(alt.Data(values=[{"x": 0}])).mark_rule(color=MUTED, strokeDash=[3, 3]).encode(x="x:Q")
    return finish(zero + span + dot + label, 62 * len(frame) + 40)
