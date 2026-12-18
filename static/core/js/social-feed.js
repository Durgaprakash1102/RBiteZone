
(() => {
    const config = document.getElementById("feed-live-config");

    if (!config) {
        return;
    }

    const endpoint = config.dataset.liveUrl;

    if (!endpoint) {
        return;
    }

    async function refreshFeed() {
        try {
            const response = await fetch(endpoint, {
                method: "GET",
                credentials: "same-origin",
                headers: {
                    "X-Requested-With": "XMLHttpRequest"
                }
            });

            if (!response.ok) {
                return;
            }

            const data = await response.json();

            for (const post of data.posts || []) {
                const card = document.querySelector(
                    `[data-post-id="${post.id}"]`
                );

                if (!card) {
                    continue;
                }

                const likesLink = card.querySelector(
                    "[data-likes-count]"
                );

                const commentsCount = card.querySelector(
                    "[data-comments-count]"
                );

                const sharesCount = card.querySelector(
                    "[data-shares-count]"
                );

                const commentsList = card.querySelector(
                    "[data-comments-list]"
                );

                const likeButton = card.querySelector(
                    "[data-like-button]"
                );

                if (likesLink) {
                    likesLink.textContent = `${post.likes} likes`;
                }

                if (commentsCount) {
                    commentsCount.textContent = post.comments_count;
                }

                if (sharesCount) {
                    sharesCount.textContent = post.shares;
                }

                if (likeButton) {
                    const liked = Boolean(post.liked_by_me);

                    likeButton.textContent = liked ? "Liked" : "Like";
                    likeButton.classList.toggle("is-liked", liked);
                    likeButton.setAttribute(
                        "aria-pressed",
                        liked ? "true" : "false"
                    );
                }

                if (commentsList) {
                    renderComments(
                        commentsList,
                        post.comments || []
                    );
                }
            }

            document
                .querySelectorAll("[data-unread-notifications]")
                .forEach((badge) => {
                    const count = Number(
                        data.unread_notifications || 0
                    );

                    badge.textContent = String(count);
                    badge.hidden = count === 0;
                });
        } catch (error) {
            // A temporary network error should not break the page.
        }
    }

    function renderComments(container, comments) {
        const existing = Array.from(
            container.querySelectorAll("[data-live-comment]")
        );

        const existingSignature = existing
            .map((element) => element.dataset.signature || "")
            .join("|");

        const newSignature = comments
            .map((comment) => {
                return `${comment.username}:${comment.content}`;
            })
            .join("|");

        if (existingSignature === newSignature) {
            return;
        }

        container.replaceChildren();

        if (comments.length === 0) {
            const empty = document.createElement("p");

            empty.className = "muted";
            empty.dataset.noComments = "1";
            empty.textContent = "No comments yet.";

            container.appendChild(empty);
            return;
        }

        for (const comment of comments) {
            const wrapper = document.createElement("div");

            wrapper.className = "social-comment";
            wrapper.dataset.liveComment = "1";
            wrapper.dataset.signature =
                `${comment.username}:${comment.content}`;

            const author = document.createElement("strong");
            author.textContent = comment.username;

            const content = document.createElement("p");
            content.textContent = comment.content;

            wrapper.append(author, content);
            container.appendChild(wrapper);
        }
    }

    document.addEventListener("click", async (event) => {
        const button = event.target.closest(".copy-post-link");

        if (!button) {
            return;
        }

        const relativeUrl = button.dataset.url;

        if (!relativeUrl) {
            return;
        }

        const fullUrl = new URL(
            relativeUrl,
            window.location.origin
        ).href;

        try {
            await navigator.clipboard.writeText(fullUrl);

            const originalText = button.textContent;

            button.textContent = "Link copied!";

            window.setTimeout(() => {
                button.textContent = originalText || "Copy link";
            }, 1800);
        } catch (error) {
            window.prompt("Copy this post link:", fullUrl);
        }
    });

    refreshFeed();

    window.setInterval(refreshFeed, 8000);
})();
